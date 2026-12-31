"""Hosted-edition boundary tests that do not require external Supabase services."""
import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

import httpx
import pymupdf
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import SecretStr

from backend import pilot
from backend.config import settings
from backend.db import database
from backend.services import ingest

USER = UUID('11111111-1111-4111-8111-111111111111')


def configured():
    return patch.multiple(
        settings,
        pilot=True,
        app_origin='https://litflow.example',
        supabase_url='https://project.supabase.co',
        supabase_publishable_key='sb_publishable_test',
        database_url=SecretStr('postgresql://user:pass@db.example/postgres'),
        pilot_emails='Owner@Example.com, reviewer@example.com',
    )


class EndpointApp:
    """Exercise only the request boundary, with provisioning and auth mocked."""

    def __init__(self):
        app = FastAPI()
        app.add_middleware(pilot.WorkspaceMiddleware)
        app.add_api_route('/api/config', lambda: {'pilot': True})
        app.add_api_route('/api/who', self.who)
        app.add_api_route('/api/chat', self.ok, methods=['POST'])
        app.add_api_route('/api/draft', self.ok, methods=['POST'])
        app.add_api_route('/api/model', self.ok, methods=['POST'])
        app.add_api_route('/api/crash', self.crash)
        app.add_middleware(CORSMiddleware, allow_origins=['https://litflow.example'])
        self.client = TestClient(app)

    @staticmethod
    def who():
        owner = pilot.identity.get()
        return {'user': str(owner.user), 'tab': owner.tab, 'folder': str(owner.folder),
                'exists': owner.folder.is_dir()}

    @staticmethod
    def crash():
        raise RuntimeError('secret detail')

    @staticmethod
    def ok():
        return {'ok': True}


class MiddlewareTests(unittest.TestCase):
    def setUp(self):
        self.stack = patch.multiple(
            pilot,
            verify=self.verify,
            configuration=lambda: {'pilot': True, 'ready': True},
        )
        self.stack.start()
        self.addCleanup(self.stack.stop)
        self.provision = Mock(return_value=None)
        self.reserve = Mock(return_value=True)
        for name, mock in (('provision', self.provision), ('reserve', self.reserve)):
            patcher = patch.object(database, name, mock)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.api = EndpointApp().client
        self.bearer = {'Authorization': 'Bearer good'}

    @staticmethod
    async def verify(token):
        if token == 'forbidden':
            raise HTTPException(403, 'Invite required.')
        if token != 'good':
            raise HTTPException(401, 'Sign in first.')
        return USER

    def test_public_config_and_auth_boundary(self):
        self.assertEqual(self.api.get('/api/config').json(), {'pilot': True})
        self.assertEqual(self.api.get('/api/who').status_code, 401)
        self.assertEqual(self.api.get('/api/who', headers={'Authorization': 'Bearer bad'}).status_code, 401)
        self.assertEqual(self.api.get('/api/who', headers={'Authorization': 'Bearer forbidden'}).status_code, 403)
        self.assertFalse(self.provision.called)

    def test_identity_is_scoped_and_temp_folder_is_cleaned(self):
        response = self.api.get('/api/who', headers={**self.bearer, 'X-Tab': 'tab-1'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['user'], str(USER))
        self.assertEqual(data['tab'], 'tab-1')
        self.assertTrue(data['exists'])
        self.assertFalse(Path(data['folder']).exists())
        self.assertEqual(self.provision.call_count, 1)

    def test_cookie_is_read_only_and_bearer_required_for_writes(self):
        self.api.cookies.set('review_files', 'good')
        self.assertEqual(self.api.get('/api/who').status_code, 200)
        self.assertEqual(self.api.post('/api/chat', json={}).status_code, 401)
        self.assertFalse(self.reserve.called)
        self.assertEqual(self.api.delete('/api/who').status_code, 401)

    def test_quota_applies_only_to_generation_routes(self):
        self.assertEqual(self.api.post('/api/model', json={}, headers=self.bearer).status_code, 200)
        self.assertFalse(self.reserve.called)
        self.assertEqual(self.api.post('/api/chat', json={}, headers=self.bearer).status_code, 200)
        self.assertEqual(self.api.post('/api/draft', json={}, headers=self.bearer).status_code, 200)
        self.assertEqual(self.reserve.call_count, 2)
        self.reserve.return_value = False
        response = self.api.post('/api/chat', json={}, headers=self.bearer)
        self.assertEqual(response.status_code, 429)
        self.assertIn('limit', response.json()['detail'])

    def test_storage_outage_is_reported_without_running_route(self):
        self.provision.side_effect = RuntimeError('database offline')
        with self.assertLogs(level='ERROR'):
            response = self.api.get('/api/who', headers=self.bearer)
        self.assertEqual(response.status_code, 503)
        self.assertIn('unavailable', response.json()['detail'])

    def test_a_crash_is_readable_from_the_page(self):
        with self.assertLogs(level='ERROR'):
            response = self.api.get('/api/crash', headers={**self.bearer, 'Origin': 'https://litflow.example'})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers['access-control-allow-origin'], 'https://litflow.example')
        self.assertNotIn('secret', response.text)


class IndexingTests(unittest.IsolatedAsyncioTestCase):
    async def test_papers_take_turns_and_text_comes_first(self):
        running, order = [], []

        def stage(paper_id, step):
            self.assertFalse(running)
            running.append(paper_id)
            time.sleep(.01)
            running.pop()
            order.append((step, paper_id))
            return paper_id != 'broken'

        with patch.object(ingest, 'run_stage', stage), patch.object(ingest, '_one_at_a_time', asyncio.Semaphore(1)):
            await asyncio.gather(*map(ingest.process_in_turn, ('a', 'broken', 'b')))
        self.assertEqual(order, [(ingest.TEXT, 'a'), (ingest.TEXT, 'broken'), (ingest.TEXT, 'b'),
                                 (ingest.FIGURES, 'a'), (ingest.FIGURES, 'b')])

    def test_figures_are_found_in_a_separate_process(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'paper.pdf')
            with pymupdf.open() as doc:
                page = doc.new_page()
                page.draw_rect((100, 100, 400, 300), fill=(0, 0, 1))
                page.insert_text((100, 320), 'Figure 1. Map of the study area')
                doc.save(path)
            items, previews = ingest._scan_apart(path)
        self.assertIn('Map of the study area', items[0]['caption'])
        self.assertEqual(previews, [])


class FakeClient:
    status = 200
    payload = {}

    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, headers):
        return httpx.Response(self.status, json=self.payload)


class VerificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_allowlisted_verified_user(self):
        FakeClient.status = 200
        FakeClient.payload = {'id': str(USER), 'email': 'owner@example.com', 'email_confirmed_at': '2026-01-01'}
        with configured(), patch.object(pilot.httpx, 'AsyncClient', FakeClient):
            self.assertEqual(await pilot.verify('token'), USER)

    async def test_unverified_or_uninvited_user_is_rejected(self):
        cases = [
            ({'id': str(USER), 'email': 'owner@example.com'},
             HTTPException(403, 'A verified, invited email is required.')),
            ({'id': str(USER), 'email': 'stranger@example.com', 'email_confirmed_at': '2026-01-01'},
             HTTPException(403, 'A verified, invited email is required.')),
            ({'id': 'not-a-uuid', 'email': 'owner@example.com', 'email_confirmed_at': '2026-01-01'},
             HTTPException(401, 'Please sign in again.')),
        ]
        for payload, expected in cases:
            FakeClient.status = 200
            FakeClient.payload = payload
            with configured(), patch.object(pilot.httpx, 'AsyncClient', FakeClient):
                with self.assertRaises(HTTPException) as caught:
                    await pilot.verify('token')
                self.assertEqual(caught.exception.status_code, expected.status_code)
                self.assertEqual(caught.exception.detail, expected.detail)

    async def test_rejected_token_and_incomplete_configuration(self):
        FakeClient.status = 401
        FakeClient.payload = {'message': 'invalid token'}
        with configured(), patch.object(pilot.httpx, 'AsyncClient', FakeClient):
            with self.assertRaises(HTTPException) as caught:
                await pilot.verify('token')
            self.assertEqual(caught.exception.status_code, 401)

        with patch.object(settings, 'pilot', True), patch.object(settings, 'database_url', SecretStr('')):
            self.assertFalse(pilot.configuration()['ready'])
            with self.assertRaises(HTTPException) as caught:
                await pilot.verify('token')
            self.assertEqual(caught.exception.status_code, 401)
