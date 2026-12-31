"""Single-worker pilot: verify the caller before binding any workspace resources."""
import logging
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.config import settings


@dataclass(frozen=True)
class Identity:
    user: UUID
    token: str
    folder: Path
    tab: str

    @property
    def schema(self) -> str:
        return 'review_' + self.user.hex


identity: ContextVar[Identity] = ContextVar('identity')


def configuration() -> dict:
    if not settings.pilot:
        return {'pilot': False}
    database = settings.database_url.get_secret_value()
    ready = bool(settings.supabase_url and settings.supabase_publishable_key
                 and settings.pilot_emails.strip()
                 and database.startswith(('postgresql://', 'postgres://', 'postgresql+psycopg://')))
    return {'pilot': True, 'ready': ready, 'url': settings.supabase_url,
            'key': settings.supabase_publishable_key if ready else ''}


def headers(token: str) -> dict:
    return {'apikey': settings.supabase_publishable_key, 'Authorization': 'Bearer ' + token}


async def verify(token: str) -> UUID:
    if not token or not configuration()['ready']:
        raise HTTPException(401, 'Sign in to an enabled workspace.')
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            response = await client.get(settings.supabase_url + '/auth/v1/user', headers=headers(token))
        except httpx.HTTPError as exc:
            raise HTTPException(503, 'Sign-in service unavailable.') from exc
    if not response.is_success:
        raise HTTPException(401, 'Please sign in again.')
    try:
        user = response.json()
        user_id = UUID(user['id'])
        email = str(user.get('email') or '').casefold()
    except (ValueError, TypeError, KeyError):
        raise HTTPException(401, 'Please sign in again.') from None
    allowed = {address.strip().casefold() for address in settings.pilot_emails.split(',') if address.strip()}
    if not user.get('email_confirmed_at') or email not in allowed:
        raise HTTPException(403, 'A verified, invited email is required.')
    return user_id


class WorkspaceMiddleware:
    """Keep the request's temporary PDF directory alive through streaming and FileResponse."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope['type'] != 'http' or not scope['path'].startswith('/api/')
                or scope['path'] == '/api/config'):
            return await self.app(scope, receive, send)
        from backend.db import database
        req = Request(scope)
        bearer = req.headers.get('authorization', '').removeprefix('Bearer ')
        token = bearer or req.cookies.get('review_files', '')
        try:
            if req.method != 'GET' and not bearer:
                raise HTTPException(401, 'Authentication required.')
            user = await verify(token)
        except HTTPException as exc:
            return await JSONResponse({'detail': exc.detail}, status_code=exc.status_code)(scope, receive, send)
        with TemporaryDirectory() as folder:
            context = identity.set(Identity(user, token, Path(folder), req.headers.get('x-tab', '')))
            try:
                try:
                    await run_in_threadpool(database.provision)
                    if req.method == 'POST' and scope['path'].startswith(('/api/chat', '/api/draft')):
                        if not await run_in_threadpool(database.reserve):
                            return await JSONResponse({'detail': 'Daily request limit reached.'}, status_code=429)(
                                scope, receive, send)
                except Exception:
                    logging.exception('Workspace provisioning failed')
                    return await JSONResponse({'detail': 'Workspace storage is unavailable.'}, status_code=503)(
                        scope, receive, send)
                await self._answer(scope, receive, send)
            finally:
                identity.reset(context)

    async def _answer(self, scope, receive, send):
        """Turn a crash into a readable reply.

        Starlette's own 500 is sent outside the CORS layer, so a page on another domain cannot
        read it and reports the whole server as unreachable.
        """
        started = False

        async def watch(message):
            nonlocal started
            started = started or message['type'] == 'http.response.start'
            await send(message)
        try:
            await self.app(scope, receive, watch)
        except Exception:
            logging.exception('Request failed: %s %s', scope['method'], scope['path'])
            if not started:
                await JSONResponse({'detail': 'Something went wrong on the server. Please try again later.'},
                                   status_code=500)(scope, receive, send)


def storage(method: str, paper_id: str, data: bytes | None = None) -> bytes:
    owner = identity.get()
    url = f'{settings.supabase_url}/storage/v1/object/reviews/{owner.user}/{UUID(paper_id).hex}.pdf'
    response = httpx.request(method, url, headers={**headers(owner.token), 'Content-Type': 'application/pdf'},
                             content=data, timeout=60)
    if method != 'DELETE' or response.status_code != 404:
        response.raise_for_status()
    return response.content
