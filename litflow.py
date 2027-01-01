"""Install and start LitFlow on this computer.

    python litflow.py                 set up whatever is missing, then open the app
    python litflow.py --setup-only    set up and stop
    python litflow.py --model NAME    choose the answer model on the first run

Uses only the standard library, because it runs before anything is installed. Every step is skipped
when its result is already up to date, so the same command serves first runs, updates and daily use.
"""
import argparse
import hashlib
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / '.venv'
PYTHON = VENV / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
FRONTEND = ROOT / 'frontend'
ENV = ROOT / '.env'
PORTS = range(8080, 8090)
OLLAMA = 'http://127.0.0.1:11434'
# Least GPU memory in GB for each answer model. The model, its working memory, the search model and
# the desktop all have to fit: once part of a model spills to the CPU, answers become many times slower.
MODELS = [(23, 'qwen3-vl:30b-a3b-instruct'), (9.5, 'qwen3-vl:8b-instruct'), (5.5, 'qwen3-vl:4b-instruct'),
          (0, 'qwen3-vl:2b-instruct')]


def say(text: str) -> None:
    print(text, flush=True)


def run(*command, **options) -> None:
    if subprocess.run([str(part) for part in command], cwd=ROOT, **options).returncode:
        raise SystemExit('\nThat step failed. The reason is in the output above. Fix it and run this command again.')


def fetch(url: str, timeout: float = 2):
    """Return parsed JSON, or None if nothing useful answers."""
    try:
        # No proxy: these are all addresses on this computer.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None


def fingerprint(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        for file in sorted(path.rglob('*')) if path.is_dir() else [path]:
            if file.is_file():
                digest.update(file.relative_to(ROOT).as_posix().encode() + file.read_bytes())
    return digest.hexdigest()


def once(stamp: Path, state: str, work) -> None:
    """Do the work only when its inputs changed since it last succeeded."""
    if not stamp.is_file() or stamp.read_text() != state:
        work()
        stamp.write_text(state)


def install_python() -> None:
    requirements = ROOT / 'backend' / 'requirements.txt'
    if not PYTHON.is_file():
        say('Creating a private Python environment')
        venv.create(VENV, with_pip=True)

    def work():
        say('Installing Python packages')
        run(PYTHON, '-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', requirements)

    once(VENV / '.litflow', fingerprint(requirements), work)


def build_interface() -> None:
    sources = [FRONTEND / name for name in ('src', 'public', 'index.html', 'package-lock.json', 'tailwind.config.ts',
                                            'vite.config.ts', 'tsconfig.json', 'postcss.config.js')]

    def work():
        npm = shutil.which('npm')
        if not npm:
            raise SystemExit('Node.js is needed to build the interface. Install version 22 or newer from '
                             'https://nodejs.org, open a new terminal and run this command again.')
        say('Building the interface')
        # VITE_API_BASE would point this build at the hosted server.
        env = {key: value for key, value in os.environ.items() if key != 'VITE_API_BASE'}
        run(npm, '--prefix', FRONTEND, 'ci', '--no-audit', '--no-fund', '--loglevel=error', env=env)
        run(npm, '--prefix', FRONTEND, 'run', 'build', env=env)

    once(FRONTEND / 'dist' / '.litflow', fingerprint(*sources), work)


def gpu_memory() -> float | None:
    """GB a model can use, or None when this computer does not say."""
    if sys.platform == 'darwin' and platform.machine() == 'arm64':
        total = subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True).stdout
        return int(total) / 2**30 * .65 if total.strip().isdigit() else None  # memory is shared with the system
    if tool := shutil.which('nvidia-smi'):
        found = subprocess.run([tool, '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                               capture_output=True, text=True).stdout.split()
        if found and all(value.isdigit() for value in found):
            return max(map(int, found)) / 1024
    return None


def suitable_model(memory: float | None) -> str:
    # Unknown hardware, such as an AMD card, gets the middle choice. Settings can change it later.
    return next(name for least, name in MODELS if (6 if memory is None else memory) >= least)


def configure(model: str | None) -> None:
    """Write .env on the first run only: afterwards it belongs to the user."""
    if ENV.is_file():
        if model:
            say('.env already exists, so --model was ignored. Choose models in Settings inside the app.')
        return
    memory = gpu_memory()
    chosen = model or suitable_model(memory)
    say(f"Answer model: {chosen} ({f'{memory:.0f} GB of GPU memory' if memory else 'GPU memory unknown'})")
    lines = (ROOT / '.env.example').read_text(encoding='utf-8').splitlines()
    ENV.write_text('\n'.join(f'LOCAL_LLM_MODEL={chosen}' if line.startswith('LOCAL_LLM_MODEL=') else line
                             for line in lines) + '\n', encoding='utf-8')


def setting(name: str) -> str:
    if name in os.environ:
        return os.environ[name]
    for line in ENV.read_text(encoding='utf-8-sig').splitlines():
        key, _, value = line.partition('=')
        if key.strip().upper() == name:
            return value.strip().strip('\'"')
    return ''


def start_ollama() -> subprocess.Popen | None:
    """Make sure Ollama answers. Returns the process only if this script started it."""
    if ':11434' not in (setting('LOCAL_LLM_BASE_URL') or OLLAMA) or fetch(OLLAMA + '/api/version'):
        return None
    usual = Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs' / 'Ollama' / 'ollama.exe'
    program = shutil.which('ollama') or (str(usual) if usual.is_file() else None)
    if not program:
        raise SystemExit('LitFlow runs its AI models with Ollama. Install it from https://ollama.com/download, '
                         'open a new terminal and run this command again.')
    say('Starting Ollama')
    process = subprocess.Popen([program, 'serve'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if fetch(OLLAMA + '/api/version'):
            return process
        time.sleep(.5)
    process.terminate()
    raise SystemExit('Ollama did not start. Open the Ollama app yourself, then run this command again.')


def answers(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(.2)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def running_at() -> str | None:
    """A LitFlow that is already open. Two servers must never share one library."""
    for port in filter(answers, PORTS):
        config = fetch(f'http://127.0.0.1:{port}/api/config')
        if isinstance(config, dict) and config.get('pilot') is False:
            return f'http://127.0.0.1:{port}'
    return None


def free_port() -> int:
    for port in PORTS:
        if answers(port):  # Windows can let two programs bind one port, so binding alone proves nothing
            continue
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise SystemExit(f'Ports {PORTS.start} to {PORTS.stop - 1} are all in use. Close another program and try again.')


def open_when_ready(url: str) -> None:
    for _ in range(240):
        if fetch(url + '/api/config'):
            say(f'\nLitFlow is open at {url}\nKeep this window open while you use it. Press Ctrl+C to stop.\n')
            webbrowser.open(url)
            return
        time.sleep(.5)


def serve() -> int:
    port = free_port()
    threading.Thread(target=open_when_ready, args=(f'http://127.0.0.1:{port}',), daemon=True).start()
    server = subprocess.Popen([str(PYTHON), '-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1',
                               '--port', str(port), '--workers', '1', '--log-level', 'warning'], cwd=ROOT)
    while True:
        try:
            return server.wait()
        except KeyboardInterrupt:
            # Ctrl+C reaches the server too. Wait for it to close the library properly.
            say('Stopping')


def main() -> int:
    parser = argparse.ArgumentParser(description='Install and start LitFlow on this computer.')
    parser.add_argument('--setup-only', action='store_true', help='set everything up without starting the app')
    parser.add_argument('--model', help='answer model for the first run, as an Ollama tag')
    options = parser.parse_args()
    if sys.version_info < (3, 12):
        raise SystemExit(f'LitFlow needs Python 3.12 or 3.13. This is {platform.python_version()}.')
    if url := running_at():
        say(f'LitFlow is already running at {url}')
        if not options.setup_only:
            webbrowser.open(url)
        return 0
    install_python()
    build_interface()
    configure(options.model)
    ollama = start_ollama()
    try:
        say('Checking the AI models')
        run(PYTHON, '-m', 'backend.setup_models')
        if options.setup_only:
            say('LitFlow is ready. Start it with: python litflow.py')
            return 0
        return serve()
    finally:
        if ollama:
            ollama.terminate()


if __name__ == '__main__':
    sys.exit(main())
