"""Exercise the local review workflow with synthetic PDFs and an isolated index."""
import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import chromadb
import httpx
import pymupdf
from chromadb.config import Settings
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import create_engine

from backend.config import settings
from backend.db import database
from backend.main import app
from backend.services import llm_client, vector_store


def pdf(year: int, finding: str) -> bytes:
    with pymupdf.open() as doc:
        doc.set_metadata({'author': 'Chen', 'title': f'Reading speed study {year}'})
        doc.new_page().insert_text((50, 80), f'Published {year}. Method: randomized trial with 100 readers.')
        doc.new_page().insert_text((50, 80), 'Findings: ' + finding)
        return doc.tobytes()


class Workflow(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(settings, 'data_dir', path))
        engine = create_engine(f'sqlite:///{path / "test.db"}', connect_args={'check_same_thread': False})
        event.listen(engine, 'connect', database.enable_cascades)
        stack.callback(engine.dispose)
        stack.enter_context(patch.object(database, 'engine', engine))
        client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
        collection = client.create_collection('test_chunks')
        stack.callback(client.delete_collection, 'test_chunks')
        stack.enter_context(patch.object(vector_store, 'collection', return_value=collection))
        self.api = stack.enter_context(TestClient(app))

    def test_model_selection(self):
        api = self.api
        def server(request):
            if request.url.path == '/api/tags':
                return httpx.Response(200, json={'models': [
                    {'name': 'nemotron-3-nano:4b'}, {'name': 'qwen3:4b'},
                    {'name': 'remote', 'remote_model': 'external'}, {'name': 'example:cloud'},
                ]})
            if request.url.path == '/api/pull':
                return httpx.Response(200, text='{"total":100,"completed":40}\n{"status":"success"}\n')
            self.assertEqual(json.loads(request.content)['model'], 'qwen3:4b')
            return httpx.Response(200, json={'choices': [{'message': {'content': '[P1] Study.'}}]})

        with patch.object(llm_client, 'ollama', True), patch.object(
            llm_client.transport, '_transport', httpx.MockTransport(server)
        ):
            self.assertEqual(api.get('/api/health').json()['models'], ['nemotron-3-nano:4b', 'qwen3:4b'])
            self.assertEqual(api.put('/api/model', json={'model': 'qwen3:4b'}).status_code, 200)
            self.assertEqual(api.put('/api/model', json={'model': 'remote'}).status_code, 422)
            self.assertEqual(api.get('/api/health').json()['model'], 'qwen3:4b')
            api.post('/api/papers', files={'file': ('study.pdf', pdf(2025, 'Faster.'))})
            self.assertIn('[P1] Study.', api.post('/api/draft', json={}).json()['draft'])
            self.assertEqual(api.post('/api/model/install', json={'model': 'unknown'}).status_code, 422)
            download = api.post('/api/model/install', json={'model': 'deepseek-r1:1.5b'})
            self.assertIn('"progress": 40', download.text)
            self.assertIn('"done": true', download.text)

    def test_figure_search_and_generation(self):
        api = self.api
        with pymupdf.open() as image:
            canvas = image.new_page(width=400, height=130)
            canvas.insert_text((40, 65), 'Encoder to Decoder', fontsize=28)
            raster = canvas.get_pixmap().tobytes('png')
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40, 45), 'The encoder sends features to the decoder.')
            page.insert_image(pymupdf.Rect(40, 70, 440, 200), stream=raster)
            page.insert_text((40, 218), 'Fig. 1: Proposed architecture.')
            page = doc.new_page()
            page.draw_rect((55, 60, 300, 180))
            page.insert_text((65, 110), 'Accuracy')
            page.insert_text((55, 200), 'Figure 2. Validation accuracy.')
            paper = api.post('/api/papers', files={'file': ('study.pdf', doc.tobytes())}).json()['id']
        other = api.post('/api/papers', files={'file': ('other.pdf', pdf(2023, 'No diagram.'))}).json()['id']

        def visual(scope, question, mode='auto'):
            response = api.post('/api/chat' + scope, json={'question': question, 'mode': mode})
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
            self.assertTrue(events[-1].get('done'), events)
            return next(e['visual'] for e in events if 'visual' in e)

        self.assertEqual(visual('/' + other, 'Show the proposed architecture diagram')['kind'], 'missing')
        hit = visual('', 'Show the proposed architecture diagram')['items'][0]
        self.assertEqual((hit['paper_id'], hit['page'], hit['native']), (paper, 1, True))
        self.assertEqual(visual('/' + paper, 'encoder', 'figure')['items'][0]['page'], 1)
        url = f'/api/papers/{paper}/figures/'
        image = api.get(url + '0?original=true')
        self.assertEqual(pymupdf.Pixmap(image.content).samples, pymupdf.Pixmap(raster).samples)
        vector = visual('/' + paper, 'Show Fig. 2')['items'][0]
        self.assertEqual((vector['page'], vector['native']), (2, False))
        self.assertEqual(api.get(url + '1').headers['content-type'], 'image/png')
        self.assertEqual(visual('', 'Find the rainfall diagram')['kind'], 'missing')
        self.assertEqual(api.get(url + '8').status_code, 404)
        result = {'links': [{'start': 'Encoder', 'end': 'Decoder', 'quote': 'The encoder sends features to the decoder.'},
                            {'start': 'A', 'end': 'B', 'quote': 'Something never mentioned.'}]}
        with patch.object(llm_client, 'complete', return_value=json.dumps(result)):
            diagram = visual('/' + paper, 'Generate a diagram of the architecture')
            self.assertEqual(len(diagram['links']), 1)
            self.assertEqual(api.get('/api/chat/' + paper + '/history').json()[-1]['visual'], diagram)
        api.delete('/api/papers/' + paper)
        self.assertEqual(api.get(url + '0').status_code, 404)

    def test_paper_identity_and_conversation_isolation(self):
        api = self.api
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((50, 50), 'Journal of Literacy', fontsize=9)
            page.insert_text((50, 100), 'How Readers Learn', fontsize=20)
            page.insert_text((50, 200), 'The study recorded reading speed.', fontsize=11)
            data = doc.tobytes()
        first = api.post('/api/papers', files={'file': ('study-45.pdf', data)}).json()
        second = api.post('/api/papers', files={'file': ('other.pdf', pdf(2025, 'Faster.'))}).json()
        self.assertEqual(first['title'], 'How Readers Learn')
        a = '/api/chat/' + first['id']
        b = '/api/chat/' + second['id']
        with patch.object(vector_store, 'ready', return_value=False):
            question = "What's the name of this PDF?"
            self.assertIn('How Readers Learn', api.post(a, json={'question': question}).text)
            self.assertIn('Reading speed study 2025', api.post(b, json={'question': 'Title?'}).text)
        history = api.get(a + '/history').json()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]['content'], question)
        self.assertIn('study-45.pdf', history[1]['content'])
        self.assertEqual(history[1]['sources'][0]['paper_id'], first['id'])
        prompts = []

        async def answer(messages, *, model):
            prompts.append(messages)
            yield 'A saved reply.'

        with patch.object(llm_client, 'stream', answer):
            api.post(a, json={'question': 'What did the paper measure?'})
            self.assertEqual(prompts[0][1]['content'], question)
            self.assertIn('How Readers Learn', prompts[0][-1]['content'])
            self.assertIn('A saved reply.', api.get(a + '/history').json()[-1]['content'])
            api.post('/api/pins', json={'paper_id': first['id'], 'content': 'A saved reply.'})
            self.assertEqual(api.delete(a + '/history').status_code, 204)
            self.assertEqual(api.get(a + '/history').json(), [])
            self.assertEqual(len(api.get(b + '/history').json()), 2)
            self.assertEqual(len(api.get('/api/pins').json()), 1)
            api.post(a, json={'question': 'What is the name of the dataset in the paper?'})
            self.assertEqual([m['role'] for m in prompts[-1]], ['system', 'user'])

    def test_workflow(self):
        api = self.api
        self.assertTrue(vector_store.ready(), 'Run python -m backend.services.vector_store first')
        self.assertEqual(api.post('/api/papers', files={'file': ('bad.pdf', b'bad')}).status_code, 422)
        papers = []
        for year, finding in [(2024, 'Speed rose 20 percent.'), (2020, 'Speed fell 10 percent.')]:
            data = pdf(year, finding)
            response = api.post('/api/papers', files={'file': ('test.pdf', data)})
            self.assertEqual(response.status_code, 201, response.text)
            papers.append(response.json()['id'])
        self.assertEqual(api.post('/api/papers', files={'file': ('copy.pdf', data)}).status_code, 409)
        self.assertEqual([p['year'] for p in api.get('/api/papers/timeline').json()], [2020, 2024])
        latest, earlier = papers
        live = os.getenv('LITFLOW_LIVE') == '1'
        prompts = []

        async def answer(messages, *, model):
            yield 'Speed rose '
            yield '20 percent. [Chen, 2024, p. 2]'

        async def complete(system, prompt, *, model, response_schema=None):
            prompts.append(prompt)
            if response_schema:
                if len(prompts) == 1:
                    return 'invalid JSON'
                return '```json\n{"Method": "trial"}\n```'
            return 'The studies involved speed. [P1] [P2]'

        with ExitStack() as stack:
            if not live:
                stack.enter_context(patch.object(llm_client, 'stream', answer))
                stack.enter_context(patch.object(llm_client, 'complete', complete))
            for suffix in ('', '/' + latest):
                response = api.post('/api/chat' + suffix, json={'question': 'How did reading speed change in 2024?'})
                events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
                self.assertTrue(events[-1].get('done'), events[-1])
                ids = {s['paper_id'] for s in events[0]['sources']}
                self.assertEqual(ids, {latest} if suffix else set(papers))
                text = ''.join(e.get('token', '') for e in events)
                self.assertIn('[Chen, 2024, p. 2]', text)
            pin = api.post('/api/pins', json={'paper_id': latest, 'content': 'Look into sampling bias.'})
            self.assertEqual(pin.status_code, 201, pin.text)
            api.post('/api/pins', json={'content': 'Focus on robustness.'})
            cols = api.post('/api/table/columns', json=[{'name': 'Method'}, {'name': 'Notes'}]).json()['columns']
            cell_url = f"/api/table/cells/{latest}/{cols[1]['id']}"
            api.put(cell_url, json={'value': 'A & B | 20%'})
            result = api.post('/api/table/extract/' + latest)
            self.assertEqual(result.status_code, 200, result.text)
            row = result.json()['values'][latest]
            self.assertTrue(row[str(cols[0]['id'])])
            self.assertEqual(row[str(cols[1]['id'])], 'A & B | 20%')
            for fmt, expected in [('csv', 'A & B'), ('md', r'B \|'), ('tex', r'A \& B')]:
                self.assertIn(expected, api.get('/api/table/export/' + fmt).text)
            result = api.post('/api/draft', json={})
            self.assertEqual(result.status_code, 200, result.text)
            draft = result.json()['draft']
            self.assertIn('Reading speed study 2024', draft)
            self.assertIn('Reading speed study 2020', draft)
            if not live:
                self.assertEqual(len(prompts), 3)
                self.assertIn('sampling bias', prompts[-1])
                self.assertIn('robustness', prompts[-1])
                self.assertIn('A & B', prompts[-1])
                self.assertNotIn('100 readers', prompts[-1])
        self.assertEqual(api.delete('/api/papers/' + latest).status_code, 204)
        self.assertEqual(len(api.get('/api/pins').json()), 1)
        self.assertNotIn(latest, api.get('/api/table').json()['values'])
        self.assertEqual({s[0] for s in vector_store.search('reading', None)}, {earlier})
