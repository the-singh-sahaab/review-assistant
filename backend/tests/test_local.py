"""The local edition: choosing models for the hardware, and changing search models safely."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import numpy as np

import litflow
from backend.config import settings
from backend.services import ingest, llm_client, text_encoder, vector_store
from backend.tests.workspace import Workspace, pdf

GEMMA = 'embeddinggemma:300m'


class Launcher(unittest.TestCase):
    def test_model_fits_the_graphics_card(self):
        for memory, size in {4: '2b', 6: '4b', 8: '4b', 9.99: '8b', 16: '8b', 23.99: '30b', None: '4b'}.items():
            with self.subTest(memory=memory):
                self.assertIn(f':{size}-', litflow.suitable_model(memory))

    def test_first_run_writes_env_and_later_runs_leave_it_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / '.env'
            with patch.object(litflow, 'ENV', env), patch.object(litflow, 'gpu_memory', return_value=12), \
                    patch.object(litflow, 'say'), patch.dict('os.environ', clear=False) as environ:
                environ.pop('LOCAL_LLM_MODEL', None)
                litflow.configure(None)
                self.assertEqual(litflow.setting('LOCAL_LLM_MODEL'), 'qwen3-vl:8b-instruct')
                env.write_text('LOCAL_LLM_MODEL=mine')
                litflow.configure('other')
                self.assertEqual(litflow.setting('LOCAL_LLM_MODEL'), 'mine')

    def test_work_repeats_only_after_a_change_or_a_failure(self):
        work = MagicMock()
        with tempfile.TemporaryDirectory() as folder:
            stamp = Path(folder) / 'stamp'
            with self.assertRaises(SystemExit):
                litflow.once(stamp, 'a', MagicMock(side_effect=SystemExit))
            for state in ('a', 'a', 'b'):
                litflow.once(stamp, state, work)
        self.assertEqual(work.call_count, 2)


class SearchModel(unittest.TestCase):
    def test_hosted_mode_always_uses_the_small_model(self):
        with patch.object(settings, 'text_model', GEMMA), patch.object(llm_client, 'ollama', True):
            self.assertEqual(text_encoder.active(), GEMMA)
            with patch.object(settings, 'pilot', True):
                self.assertEqual(text_encoder.active(), text_encoder.MINILM)

    def test_each_model_has_its_own_index(self):
        with patch.object(text_encoder, 'active', return_value=GEMMA):
            self.assertEqual(vector_store._text_name(), 'paper_chunks_embeddinggemma_300m')
        with patch.object(text_encoder, 'active', return_value=text_encoder.MINILM):
            self.assertEqual(vector_store._text_name(), 'paper_chunks')

    def test_questions_and_passages_get_their_own_prefix_in_small_requests(self):
        sent = []

        def embed(_model, texts, _keep_alive):
            sent.append(texts)
            return np.ones((len(texts), 2))

        with patch.object(text_encoder, 'active', return_value=GEMMA), patch.object(text_encoder, '_ollama', embed):
            self.assertEqual(len(text_encoder.encode_passages(['p'] * 20)), 20)
            text_encoder.encode_query('only asked in this test')
        self.assertEqual([len(texts) for texts in sent], [16, 4, 1])
        self.assertTrue(sent[0][0].startswith('title:') and sent[2][0].startswith('task:'))

    def test_an_outage_never_falls_back_to_other_vectors(self):
        with patch.object(text_encoder, 'active', return_value=GEMMA), \
                patch.object(text_encoder, '_ollama', side_effect=httpx.ConnectError('down')), \
                self.assertRaises(llm_client.ModelError):
            text_encoder.encode_query('asked while Ollama is down')


class Reindexing(Workspace):
    def started(self, missing: set[str], problem: str | None = None) -> tuple[list[str], bool]:
        """Start the indexer with its workers replaced, and report what it queued."""
        with patch.object(settings, 'index_workers', 1), patch.object(ingest, 'ProcessPoolExecutor'), \
                patch.object(ingest, 'Thread'), patch.object(ingest, 'enqueue') as queued, \
                patch.object(vector_store, 'missing', return_value=missing), \
                patch.object(vector_store, 'problem', return_value=problem), \
                patch.object(vector_store, 'drop_unused') as dropped:
            ingest.start()
            ingest.stop()
        return [call.args[0] for call in queued.call_args_list], dropped.called

    def test_papers_follow_a_new_search_model_before_old_vectors_go(self):
        paper = self.upload(pdf('Reading speed study', 'Speed rose 20 percent.'))
        self.assertEqual(vector_store.missing([paper, 'absent']), {'absent'})
        self.assertEqual(self.started(set()), ([], True))
        self.assertEqual(self.started({paper}), ([paper], False))
        with self.assertLogs(level='WARNING'):
            self.assertEqual(self.started({paper}, 'Ollama is not running.'), ([], False))


if __name__ == '__main__':
    unittest.main()
