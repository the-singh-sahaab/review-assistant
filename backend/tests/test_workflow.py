"""Walk through the review workflow the way the interface does."""
import json
from unittest.mock import AsyncMock, patch

import httpx
import pymupdf

from backend.services import figure_extractor, llm_client, vector_store
from backend.tests.workspace import Workspace, last, pdf, said


def replies(*tokens):
    """A stand-in model that records its prompts and streams fixed tokens."""
    prompts = []

    async def stream(messages, *, model):
        prompts.append(messages)
        for token in tokens:
            yield token

    return prompts, patch.object(llm_client, 'stream', stream)


class Library(Workspace):
    def test_upload_index_and_delete(self):
        self.assertEqual(self.api.post('/api/papers', files={'file': ('bad.pdf', b'bad')}).status_code, 422)
        data = pdf('Reading speed study', 'Method: a trial.', 'Speed rose 20 percent.')
        paper = self.upload(data)
        self.assertEqual(self.api.post('/api/papers', files={'file': ('copy.pdf', data)}).status_code, 409)
        listed = self.api.get('/api/papers').json()[0]
        self.assertEqual((listed['status'], listed['searchable'], listed['year']), ('ready', True, 2024))
        self.assertEqual(self.api.get('/api/papers/progress').json(),
                         {'total': 1, 'searchable': 1, 'ready': 1, 'failed': 0, 'active': []})
        self.api.post('/api/pins', json={'paper_id': paper, 'content': 'Check sampling.'})
        self.api.post('/api/pins', json={'content': 'Focus on robustness.'})
        self.assertEqual(self.api.delete(f'/api/papers/{paper}').status_code, 204)
        self.assertEqual([p['content'] for p in self.api.get('/api/pins').json()], ['Focus on robustness.'])
        self.assertEqual(vector_store.nearest('reading', None, 5), [])

    def test_scan_without_text_is_reported_and_not_chattable(self):
        paper = self.upload(self.blank())
        listed = self.api.get('/api/papers').json()[0]
        self.assertEqual((listed['status'], listed['searchable']), ('failed', False))
        self.assertIn('OCR', listed['index_error'])
        self.assertEqual(self.api.post(f'/api/chat/{paper}', json={'question': 'Findings?'}).status_code, 409)

    @staticmethod
    def blank() -> bytes:
        with pymupdf.open() as doc:
            doc.new_page()
            return doc.tobytes()

    def test_broken_figures_do_not_block_chat(self):
        with patch.object(figure_extractor, 'scan', side_effect=RuntimeError('bad image')), self.assertLogs(level='ERROR'):
            paper = self.upload(pdf('Reading speed study', 'Speed rose 20 percent.'))
        listed = self.api.get('/api/papers').json()[0]
        self.assertEqual((listed['status'], listed['searchable']), ('failed', True))
        _, model = replies('Speed rose [1].')
        with model:
            self.assertIn('Chen, 2024, p. 1', said(self.ask(paper, 'What happened to speed?')))


class Conversations(Workspace):
    def test_answers_are_scoped_cited_and_kept_until_cleared(self):
        first = self.upload(pdf('Reading speed study', 'Method: a trial with 100 readers.', 'Reading speed rose 20 percent.'))
        second = self.upload(pdf('Reading later study', 'Reading speed fell 10 percent.', year=2020), 'b.pdf')
        prompts, model = replies('Speed rose 20 percent [', '1', '].')
        with model:
            events = self.ask(first, 'How did reading speed change?')
            self.assertEqual({s['paper_id'] for s in last(events, 'sources')}, {first})
            self.assertRegex(said(events), r'20 percent \[Chen, 2024, p\. \d\]\.')
            self.assertIn('first_token_ms', last(events, 'stats'))
            events = self.ask('library', 'How did reading speed change?')
            self.assertEqual({s['paper_id'] for s in next(e['sources'] for e in events if 'sources' in e)}, {first, second})
            self.ask(second, 'What about its limits?')
        self.assertEqual([m['role'] for m in prompts[1]], ['system', 'user'], 'threads must not leak into each other')
        self.assertEqual(self.api.get(f'/api/chat/{first}/history').json()[0]['content'], 'How did reading speed change?')
        self.assertEqual(set(self.api.get('/api/chat/threads').json()), {first, second, 'library'})
        self.assertEqual(self.api.delete(f'/api/chat/{first}/history').status_code, 204)
        self.assertEqual(self.api.get(f'/api/chat/{first}/history').json(), [])
        self.assertEqual(len(self.api.get(f'/api/chat/{second}/history').json()), 2)

    def test_timeline_reads_oldest_first(self):
        for year in (2021, 2005, 2013):
            self.upload(pdf(f'Reading study {year}', f'Reading speed was measured with method {year}.', year=year), f'{year}.pdf')
        prompts, model = replies('It changed [1].')
        with model:
            self.ask('timeline', 'How did reading speed methods change?')
        evidence = prompts[0][-1]['content']
        positions = [evidence.index(f'Reading study {year}') for year in (2005, 2013, 2021)]
        self.assertEqual(positions, sorted(positions))

    def test_title_question_needs_no_model(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((50, 50), 'Journal of Literacy', fontsize=9)
            page.insert_text((50, 100), 'How Readers Learn', fontsize=20)
            page.insert_text((50, 200), 'The study recorded reading speed.', fontsize=11)
            doc.set_metadata({'title': '22'})
            data = doc.tobytes()
        paper = self.upload(data, 'study-45.pdf')
        reply = said(self.ask(paper, "What's the name of this PDF?"))
        self.assertIn('How Readers Learn', reply)
        self.assertIn('study-45.pdf', reply)

    def test_model_failure_keeps_the_question(self):
        paper = self.upload(pdf('Reading speed study', 'Speed rose.'))

        async def broken(messages, *, model):
            raise llm_client.ModelError('Offline.')
            yield

        with patch.object(llm_client, 'stream', broken):
            self.assertEqual(self.events(f'/api/chat/{paper}', {'question': 'Did speed rise?'})[-1], {'error': 'Offline.'})
        self.assertEqual(self.api.get(f'/api/chat/{paper}/history').json()[1]['error'], 'Offline.')


class Visuals(Workspace):
    def setUp(self):
        super().setUp()
        with pymupdf.open() as image:
            canvas = image.new_page(width=400, height=130)
            canvas.insert_text((40, 65), 'Encoder to Decoder', fontsize=28)
            self.raster = canvas.get_pixmap().tobytes('png')
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40, 45), 'The encoder sends features to the decoder.')
            page.insert_image(pymupdf.Rect(40, 70, 440, 200), stream=self.raster)
            page.insert_text((40, 218), 'Fig. 1: Proposed architecture.')
            page = doc.new_page()
            page.draw_rect((55, 60, 300, 180))
            page.insert_text((65, 110), 'Accuracy')
            page.insert_text((55, 200), 'Figure 2. Validation accuracy.')
            self.paper = self.upload(doc.tobytes())
        self.url = f'/api/papers/{self.paper}/figures/'

    def visual(self, thread, question, **options):
        return last(self.ask(thread, question, **options), 'visual')

    @patch.object(llm_client, 'complete', AsyncMock(return_value='{"title": "", "links": []}'))
    def test_find_figures(self):
        other = self.upload(pdf('Plain study', 'No pictures.'), 'other.pdf')
        self.assertIsNone(self.visual(other, 'Show the proposed architecture diagram'))
        hit = self.visual('library', 'Show the proposed architecture diagram')['items'][0]
        self.assertEqual((hit['paper_id'], hit['page'], hit['native']), (self.paper, 1, True))
        original = self.api.get(self.url + '0?original=true').content
        self.assertEqual(pymupdf.Pixmap(original).samples, pymupdf.Pixmap(self.raster).samples)
        drawn = self.visual(self.paper, 'Show Fig. 2')['items'][0]
        self.assertEqual((drawn['page'], drawn['native']), (2, False))
        self.assertEqual(self.api.get(self.url + '1').headers['content-type'], 'image/png')
        self.assertIsNone(self.visual('library', 'Find the rainfall diagram'))
        self.assertEqual(self.api.get(self.url + '8').status_code, 404)

    def test_missing_figure_is_drawn_from_the_text(self):
        result = {'title': 'Flow', 'links': [{'start': 'Encoder', 'end': 'Decoder', 'label': '',
                                              'quote': 'The encoder sends features to the decoder.'}]}
        with patch.object(llm_client, 'complete', AsyncMock(return_value=json.dumps(result))) as model:
            events = self.ask('library', 'Find the rainfall diagram')
            self.assertEqual(last(events, 'visual')['kind'], 'diagram')
            self.assertIn('No figure in your library', ''.join(event.get('token', '') for event in events))
            self.assertEqual(self.visual('library', 'Show Fig. 9')['kind'], 'missing')
            shown = self.visual(self.paper, 'Show the main figure')['items']
            self.assertEqual([figure['page'] for figure in shown], [1, 2])
        model.assert_awaited_once()

    def test_explain_sends_the_image_to_a_vision_model(self):
        prompts, model = replies('A flow from encoder to decoder.')
        with model, patch.object(llm_client, 'vision_model', AsyncMock(return_value='sees')):
            events = self.ask(self.paper, 'Explain this figure', mode='explain', figure={'paper_id': self.paper, 'index': 0})
        kinds = [part['type'] for part in prompts[0][-1]['content']]
        self.assertEqual(kinds, ['image_url', 'text'])
        self.assertEqual(last(events, 'visual')['items'][0]['index'], 0)

    def test_generated_flowchart_separates_quotes_from_guesses(self):
        result = {'title': 'Architecture', 'links': [
            {'start': 'Encoder', 'end': 'Decoder', 'label': 'features', 'quote': 'The encoder sends features to the decoder.'},
            {'start': 'Decoder', 'end': 'Output', 'label': '', 'quote': 'Something never mentioned.'}]}
        with patch.object(llm_client, 'complete', AsyncMock(return_value=json.dumps(result))):
            diagram = self.visual(self.paper, 'Generate a diagram of the architecture')
        self.assertEqual([bool(link['citation']) for link in diagram['links']], [True, False])
        self.assertEqual(diagram['links'][1]['quote'], '')
        self.assertEqual(self.api.get(f'/api/chat/{self.paper}/history').json()[-1]['visual'], diagram)


class Drafting(Workspace):
    def test_draft_covers_every_paper_and_uses_notes(self):
        paper = self.upload(pdf('Newer study', 'Speed rose.', year=2024))
        self.upload(pdf('Older study', 'Speed fell.', year=2010), 'old.pdf')
        self.api.post('/api/pins', json={'paper_id': paper, 'content': 'Look into sampling bias.'})
        write = AsyncMock(return_value='Only one was discussed [P1].')
        with patch.object(llm_client, 'complete', write):
            events = self.events('/api/draft', {'focus': 'robustness'})
        self.assertTrue(events[-1]['done'])
        text = ''.join(event.get('text', '') for event in events)
        self.assertIn('**Needs synthesis:** Newer study [P2]', text)
        self.assertLess(text.index('[P1] Chen (2010)'), text.index('[P2] Chen (2024)'))
        prompt = write.await_args.args[1]
        self.assertIn('sampling bias', prompt)
        self.assertIn('robustness', prompt)
        self.api.put('/api/draft', json={'content': text})
        self.assertEqual(self.api.get('/api/draft').json()['content'], text)


class Models(Workspace):
    def test_choose_and_install(self):
        def server(request):
            if request.url.path == '/api/tags':
                return httpx.Response(200, json={'models': [
                    {'name': 'small:4b'}, {'name': 'sees:4b'}, {'name': 'all-minilm', 'details': {'family': 'bert'}},
                    {'name': 'remote', 'remote_model': 'external'}, {'name': 'example:cloud'}]})
            if request.url.path == '/api/show':
                sees = json.loads(request.content)['model'] == 'sees:4b'
                return httpx.Response(200, json={'capabilities': ['completion'] + ['vision'] * sees})
            if request.url.path == '/api/pull':
                return httpx.Response(200, text='{"total":100,"completed":40}\n{"status":"success"}\n')
            return httpx.Response(200, json={'models': []})

        with patch.object(llm_client, 'ollama', True), patch.object(
                llm_client.transport, '_transport', httpx.MockTransport(server)):
            self.assertEqual(self.api.get('/api/health').json()['models'], ['sees:4b', 'small:4b'])
            self.assertEqual(self.api.put('/api/model', json={'model': 'small:4b'}).status_code, 200)
            self.assertEqual(self.api.put('/api/model', json={'model': 'remote'}).status_code, 422)
            health = self.api.get('/api/health').json()
            self.assertEqual((health['model'], health['vision']), ('small:4b', 'sees:4b'))
            self.assertEqual(self.api.post('/api/model/install', json={'model': 'unknown'}).status_code, 422)
            download = self.api.post('/api/model/install', json={'model': next(iter(health['downloads']))})
            self.assertIn('"progress": 40', download.text)
            self.assertIn('"done": true', download.text)
