"""Pull Ollama models into a running local or Compose-hosted inference server.

Examples:
    python scripts/pull_models.py
    python scripts/pull_models.py llama3.2:3b qwen3:4b deepseek-r1:1.5b
    OLLAMA_URL=http://127.0.0.1:11434 python scripts/pull_models.py nemotron-3-nano:4b
"""
import json
import os
import sys
import urllib.error
import urllib.request

RECOMMENDED = ['llama3.2:3b', 'qwen3:4b', 'nemotron-3-nano:4b']
URL = os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/') + '/api/pull'


def pull(model: str) -> None:
    request = urllib.request.Request(
        URL,
        data=json.dumps({'model': model, 'stream': True}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    last = ''
    try:
        with urllib.request.urlopen(request, timeout=3600) as response:
            for raw in response:
                if not raw.strip():
                    continue
                event = json.loads(raw)
                if event.get('error'):
                    raise RuntimeError(event['error'])
                status = event.get('status', '')
                if event.get('total'):
                    percent = round(event.get('completed', 0) * 100 / event['total'])
                    line = f'{model}: {status} {percent}%'
                else:
                    line = f'{model}: {status}'
                if line != last:
                    print(line, flush=True)
                    last = line
    except urllib.error.URLError as exc:
        raise SystemExit(f'Cannot reach Ollama at {URL}: {exc.reason}') from exc


def main() -> None:
    models = sys.argv[1:] or RECOMMENDED
    print('Pulling:', ', '.join(models))
    for model in models:
        pull(model)
    print('Done. The weights are stored in Ollama\'s persistent volume.')


if __name__ == '__main__':
    main()
