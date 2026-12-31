import asyncio
import logging
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.config import settings
from backend.db.database import initialize, workspace
from backend.pilot import WorkspaceMiddleware, configuration, identity
from backend.services.browser_model import connect
from backend.routers import chat, draft, models, papers, pins
from backend.services import ingest, llm_client, text_encoder, vector_store


log = logging.getLogger(__name__)


def _warm_search() -> None:
    """Load the encoder and index now, so the first question does not pay for it."""
    try:
        if settings.pilot:
            text_encoder.encode_query('warm-up')
            text_encoder.release()
        elif vector_store.ready():
            vector_store.nearest('warm-up', None, 1)
            vector_store.nearest_figures('warm-up', None, 1)
    except Exception:
        log.warning('Search warm-up failed; the first question will retry.', exc_info=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    threading.Thread(target=_warm_search, daemon=True).start()
    ingest.start()
    async with llm_client.connection():
        warming = None
        if not settings.pilot:
            with Session(workspace()) as db:
                warming = asyncio.create_task(llm_client.preload(llm_client.selected(db)))
        yield
        if warming:
            warming.cancel()
    ingest.stop()


app = FastAPI(title='LitFlow', lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get('/api/config')
def public_config(response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return configuration()


if settings.pilot:
    app.add_middleware(WorkspaceMiddleware)
    # Loopback names keep health checks working. In split hosting the backend's own
    # public hostname differs from APP_ORIGIN (the frontend), so allow it explicitly
    # via ALLOWED_HOSTS or the host-specific environment variable set by the platform.
    hosts = [urlsplit(settings.app_origin).hostname, 'localhost', '127.0.0.1',
             *(host.strip() for host in settings.allowed_hosts.split(',') if host.strip()),
             os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')]
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=[host for host in dict.fromkeys(hosts) if host])
    # Added last so it wraps the auth middleware and can answer preflight requests
    # from the separately hosted frontend before any token check runs.
    app.add_middleware(CORSMiddleware, allow_origins=[settings.app_origin],
                       allow_methods=['GET', 'POST', 'DELETE', 'PUT'],
                       allow_headers=['Authorization', 'Content-Type', 'X-Tab'])
    app.websocket('/inference')(connect)

    @app.post('/api/session')
    def file_session(response: Response):
        # Native PDF, PNG and CSV links cannot attach an Authorization header. Lax (not
        # Strict) so top-level navigations from a separately hosted frontend still carry
        # it; writes always require the bearer header, so this stays read-only.
        response.set_cookie('review_files', identity.get().token, max_age=3600, httponly=True,
                            samesite='lax', secure=settings.app_origin.startswith('https:'), path='/api/')
        return {'user': str(identity.get().user)}

    @app.delete('/api/session')
    def sign_out(response: Response):
        response.delete_cookie('review_files', path='/api/', httponly=True,
                               secure=settings.app_origin.startswith('https:'), samesite='lax')
        return {'ok': True}
else:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', 'testserver'])
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
                       allow_methods=['GET', 'POST', 'DELETE', 'PUT'], allow_headers=['Content-Type'])


@app.exception_handler(llm_client.ModelError)
async def model_error(_request, exc):
    return JSONResponse({'detail': str(exc)}, status_code=503)


for module in (models, papers, chat, pins, draft):
    app.include_router(module.router, prefix='/api')

build = Path(__file__).resolve().parents[1] / 'frontend' / 'dist'
if build.is_dir():
    app.mount('/', StaticFiles(directory=build, html=True))
