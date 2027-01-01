"""Shared fixture: a real app on a temporary database and index, with no model server."""
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import chromadb
import pymupdf
from chromadb.config import Settings
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import create_engine

from backend.config import settings
from backend.db import database
from backend.main import app
from backend.services import image_encoder, llm_client, text_encoder, vector_store


def pdf(title: str, *pages: str, year: int = 2024, author: str = 'Chen') -> bytes:
    with pymupdf.open() as doc:
        doc.set_metadata({'author': author, 'title': title})
        for number, text in enumerate(pages):
            published = f'Published {year}. ' if number == 0 else ''
            doc.new_page().insert_textbox((50, 80, 550, 700), published + text)
        return doc.tobytes()


class Workspace(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        path = Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        engine = create_engine(f'sqlite:///{path / "test.db"}', connect_args={'check_same_thread': False})
        event.listen(engine, 'connect', database.enable_cascades)
        stack.callback(engine.dispose)
        client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
        names = [f'{kind}_{uuid4().hex}' for kind in ('text', 'figures')]
        text, figures = (client.create_collection(name) for name in names)
        for name in names:
            stack.callback(client.delete_collection, name)
        for target, name, value in [
            (settings, 'data_dir', path), (settings, 'index_workers', 0), (settings, 'text_model', ''), (database, 'engine', engine),
            (vector_store, 'collection', lambda: text), (vector_store, 'figures', lambda: figures),
            # CPU text vectors and captions only: results must not depend on what is installed here.
            (text_encoder, '_on_gpu', lambda texts: None), (image_encoder, 'ready', lambda: False),
            (llm_client, 'preload', AsyncMock()), (llm_client, '_cache', {}),
        ]:
            stack.enter_context(patch.object(target, name, value))
        self.assertTrue(text_encoder.ready(), 'Run python -m backend.setup_models --text-only first')
        self.api = stack.enter_context(TestClient(app))

    def upload(self, data: bytes, name: str = 'study.pdf') -> str:
        response = self.api.post('/api/papers', files={'file': (name, data)})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()['id']

    def events(self, path: str, body: dict) -> list[dict]:
        response = self.api.post(path, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]

    def ask(self, thread: str, question: str, **options) -> list[dict]:
        events = self.events(f'/api/chat/{thread}', {'question': question, **options})
        self.assertTrue(events[-1].get('done'), events)
        return events


def said(events: list[dict]) -> str:
    return ''.join(event.get('token', '') for event in events)


def last(events: list[dict], key: str):
    return next((event[key] for event in reversed(events) if key in event), None)
