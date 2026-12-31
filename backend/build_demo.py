"""Record the public demo: python -m backend.build_demo <folder with the sample PDFs>

The demo must work while the free server sleeps and must never touch anyone's workspace, so it
is a set of static files. Every answer in it is what the app really replied; none is written by
hand. Run this again after changing prompts or retrieval, with Ollama running. LOCAL_LLM_MODEL
chooses the model, and the demo names it.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).parent.parent
OUT = ROOT / 'frontend' / 'public' / 'demo'
SCRIPT = json.loads((Path(__file__).parent / 'demo_script.json').read_text(encoding='utf-8'))
LONGEST = 1600  # pixels; sharp on a large screen without slowing the page


def ask(client, thread: str, body: dict) -> dict:
    message = {'role': 'assistant', 'content': ''}
    with client.stream('POST', f'/api/chat/{thread}', json=body, timeout=600) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith('data: '):
                continue
            event = json.loads(line[6:])
            if event.get('error'):
                raise RuntimeError(f"{body['question']}: {event['error']}")
            message['content'] += event.pop('token', '')
            message |= {key: value for key, value in event.items() if key in ('visual', 'sources', 'stats')}
    return message


def save_figure(client, figure: dict) -> None:
    data = client.get(f"/api/papers/{figure['paper_id']}/figures/{figure['index']}").content
    image = pymupdf.Pixmap(data)
    if image.alpha:
        image = pymupdf.Pixmap(image, 0)
    while max(image.width, image.height) > LONGEST:
        image.shrink(1)
    (OUT / f"{figure['paper_id']}-{figure['index']}.jpg").write_bytes(image.tobytes('jpg', jpg_quality=85))


def record(client, folder: Path) -> dict:
    ids = {}
    for name, paper in SCRIPT['papers'].items():
        pdf = (folder / paper['file']).read_bytes()
        reply = client.post('/api/papers', files={'file': (f'{name}.pdf', pdf, 'application/pdf')})
        reply.raise_for_status()
        ids[name] = reply.json()['id']
        details = {key: paper[key] for key in ('title', 'author', 'year')}
        client.put(f'/api/papers/{ids[name]}', json=details).raise_for_status()
        (OUT / f'{ids[name]}.pdf').write_bytes(pdf)

    answers = {}
    for thread, questions in SCRIPT['questions'].items():
        thread_id = ids.get(thread, thread)
        answers[thread_id] = []
        for question in questions:
            print(f'{thread}: {question}', flush=True)
            message = ask(client, thread_id, {'question': question})
            answers[thread_id].append({'question': question, 'message': message})
            figures = message.get('visual', {}).get('items', [])
            for number, figure in enumerate(figures):
                save_figure(client, figure)
                if number == 0:
                    body = {'question': 'Explain this figure', 'mode': 'explain',
                            'figure': {'paper_id': figure['paper_id'], 'index': figure['index']}}
                    answers[thread_id].append({**body, 'message': ask(client, thread_id, body)})
            # Each answer is replayed on its own, so none may depend on an earlier one.
            client.delete(f'/api/chat/{thread_id}/history')

    for thread, number in SCRIPT['pins']:
        thread_id = ids.get(thread, thread)
        plain = [item for item in answers[thread_id] if 'mode' not in item]
        client.post('/api/pins', json={'content': plain[number]['message']['content'].strip(),
                                       'paper_id': ids.get(thread)}).raise_for_status()
    draft = ''
    with client.stream('POST', '/api/draft', json={'focus': ''}, timeout=900) as response:
        for line in response.iter_lines():
            if line.startswith('data: '):
                event = json.loads(line[6:])
                if event.get('error'):
                    raise RuntimeError(event['error'])
                draft += event.get('text', '')
    return {
        'papers': client.get('/api/papers').json(),
        'credits': [{'id': ids[name], **{key: paper[key] for key in ('title', 'authors', 'doi')}}
                    for name, paper in SCRIPT['papers'].items()],
        'pins': client.get('/api/pins').json(),
        'answers': answers,
        'draft': draft,
        'model': client.get('/api/health').json()['model'],
    }


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.iterdir():
        old.unlink()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as data:
        # Set before the app is imported: a demo run must never open the real library.
        os.environ |= {'DATA_DIR': data, 'INDEX_WORKERS': '0', 'PILOT': 'false'}
        from fastapi.testclient import TestClient

        from backend.main import app
        with TestClient(app) as client:
            demo = record(client, folder)
    (OUT / 'data.json').write_text(json.dumps(demo, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'Saved {len(list(OUT.iterdir()))} files to {OUT}')


if __name__ == '__main__':
    main()
