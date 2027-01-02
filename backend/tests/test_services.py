"""Rules that are easy to break without noticing in the interface."""
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pymupdf
from sqlmodel import create_engine

from backend.config import settings
from backend.db import database
from backend.db.models import Paper
from backend.services import figure_search, pdf_processor, retrieval, vector_store
from backend.services.citations import CitationStream

SOURCES = [{'paper_id': 'a', 'page': 1, 'label': '[Li, 2020, p. 1]'}, {'paper_id': 'b', 'page': 4, 'label': '[Ho, 2021, p. 4]'},
           {'paper_id': 'a', 'page': 1, 'label': '[Li, 2020, p. 1]'}]


def expand(text: str, size: int) -> str:
    stream = CitationStream(SOURCES)
    return ''.join(stream.feed(text[i:i + size]) for i in range(0, len(text), size)) + stream.finish()


class Citations(unittest.TestCase):
    def test_markers_survive_any_token_boundary(self):
        text = 'Up [1, 2]. Down (Excerpt 2). Odd [9]. Range (n = 5) [see].'
        for size in (1, 2, 3, 7, 100):
            with self.subTest(size=size):
                self.assertEqual(expand(text, size), 'Up [Li, 2020, p. 1] [Ho, 2021, p. 4]. Down [Ho, 2021, p. 4]. '
                                                     'Odd . Range (n = 5) [see].')

    def test_neighbouring_markers_for_one_page_print_once(self):
        for size in (1, 100):
            self.assertEqual(expand('Up [1][3] again [3].', size), 'Up [Li, 2020, p. 1] again [Li, 2020, p. 1].')


class Retrieval(unittest.TestCase):
    def test_fusion_prefers_agreement(self):
        a, b, c = (('p', i, 1, '') for i in range(3))
        self.assertEqual(retrieval.fuse([a, b], [b, c])[0], b)

    def test_one_paper_cannot_crowd_out_the_library(self):
        hits = [('big', i, 1, '') for i in range(20)] + [('small', 0, 1, '')]
        with patch.object(retrieval, 'candidates', return_value=hits):
            self.assertEqual([hit[0] for hit in retrieval.search('x', None)], ['big', 'big', 'small'])
            self.assertEqual(len(retrieval.search('x', 'big')), 7)

    def test_timeline_keeps_early_work_visible(self):
        papers = {str(i): Paper(id=str(i), title='', author='', year=2024, pages=1, digest='') for i in range(30)}
        papers['old'] = Paper(id='old', title='', author='', year=1998, pages=1, digest='')
        papers['undated'] = Paper(id='undated', title='', author='', year=None, pages=1, digest='')
        hits = [(str(i), 0, 1, '') for i in range(30)] + [('undated', 0, 1, ''), ('old', 0, 1, '')]
        with patch.object(retrieval, 'candidates', return_value=hits):
            chosen = [hit[0] for hit in retrieval.across_time('x', papers)]
        self.assertEqual((chosen[0], len(chosen)), ('old', 10))
        self.assertNotIn('undated', chosen)

    def test_short_follow_up_searches_with_its_topic(self):
        self.assertIn('soil', retrieval.with_context('What about its limits?', 'How is soil carbon measured?'))
        self.assertEqual(retrieval.with_context('Which datasets exist?', 'Soil?'), 'Which datasets exist?')


class Understanding(unittest.TestCase):
    def test_intent(self):
        for question, expected in {
            'Show me a map of the study area': 'figure', 'Is there a flowchart of the method?': 'figure',
            'Explain figure 2': 'explain', 'Draw a flowchart of the method': 'diagram',
            'How do they map inputs to outputs?': 'text', 'What did the study find?': 'text',
        }.items():
            with self.subTest(question):
                self.assertEqual(figure_search.intent(question), expected)

    def test_junk_metadata_titles(self):
        for title in ('22', '', 'untitled', 'Microsoft Word - v3.docx', 'paper.pdf'):
            self.assertFalse(pdf_processor.usable_title(title), title)
        self.assertTrue(pdf_processor.usable_title('Attention is all you need'))
        self.assertEqual([pdf_processor.usable_author(name) for name in ('MDPI', ' Wiley Chen ')], ['', 'Wiley Chen'])

    def test_two_columns_are_not_woven_together(self):
        with tempfile.TemporaryDirectory() as folder, pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_textbox((40, 80, 280, 400), 'Left column begins and runs over several short lines of text. ' * 4)
            page.insert_textbox((320, 80, 560, 400), 'Right column is a separate argument with its own words. ' * 4)
            path = Path(folder) / 'columns.pdf'
            doc.save(path)
            text = ' '.join(pdf_processor.read_text(path)[0][0].split())
        self.assertLess(text.rindex('Left column'), text.index('Right column'))


class Storage(unittest.TestCase):
    def test_workers_starting_together_open_the_index_once(self):
        calls = []

        def build():
            calls.append(1)
            time.sleep(.05)  # long enough for every thread to arrive
            return object()

        shared = vector_store._shared(build)
        with ThreadPoolExecutor(8) as pool:
            opened = set(pool.map(lambda _: shared(), range(8)))
        self.assertEqual((len(calls), len(opened)), (1, 1))


class Migration(unittest.TestCase):
    def test_first_release_library_opens_with_its_chats(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            engine = create_engine(f'sqlite:///{Path(folder) / "old.db"}')
            with engine.begin() as db:
                db.exec_driver_sql('CREATE TABLE paper (id VARCHAR PRIMARY KEY, title VARCHAR NOT NULL, author VARCHAR NOT NULL, '
                                   'year INTEGER, pages INTEGER NOT NULL, digest VARCHAR NOT NULL, created TIMESTAMP NOT NULL)')
                db.exec_driver_sql("INSERT INTO paper VALUES ('p','T','A',2020,3,'d','2025-01-01')")
                db.exec_driver_sql('CREATE TABLE chatexchange (id VARCHAR PRIMARY KEY, paper_id VARCHAR, question VARCHAR, '
                                   'answer VARCHAR, sources JSON, error VARCHAR, created TIMESTAMP)')
                db.exec_driver_sql("INSERT INTO chatexchange VALUES ('e','p','Q?','A.','[]',NULL,'2025-01-02')")
            with patch.object(database, 'engine', engine), patch.object(settings, 'data_dir', Path(folder)):
                database.initialize()
                database.initialize()  # opening twice must change nothing
            with engine.connect() as db:
                self.assertEqual(db.exec_driver_sql('SELECT thread, paper_id, question FROM exchange').all(), [('p', 'p', 'Q?')])
                self.assertEqual(db.exec_driver_sql('SELECT index_version, abstract FROM paper').one(), (0, ''))
            engine.dispose()
