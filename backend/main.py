from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.config import settings
from backend.db.database import initialize
from backend.pilot import WorkspaceMiddleware, configuration, identity
from backend.services.browser_model import connect
from backend.routers import chat, draft, models, papers, pins, table
from backend.services import llm_client


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    async with llm_client.connection():
        yield


app = FastAPI(title='LitFlow', lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get('/api/config')
def public_config(response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return configuration()


if settings.pilot:
    app.add_middleware(WorkspaceMiddleware)
    # Loopback names keep the container health check working; public Host values are
    # still restricted to the configured APP_ORIGIN hostname.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(dict.fromkeys([
        urlsplit(settings.app_origin).hostname, 'localhost', '127.0.0.1',
    ])))
    app.websocket('/inference')(connect)

    @app.post('/api/session')
    def file_session(response: Response):
        # Native PDF, PNG and CSV links cannot attach an Authorization header.
        response.set_cookie('review_files', identity.get().token, max_age=3600, httponly=True,
                            samesite='strict', secure=settings.app_origin.startswith('https:'), path='/api/')
        return {'user': str(identity.get().user)}

    @app.delete('/api/session')
    def sign_out(response: Response):
        response.delete_cookie('review_files', path='/api/', httponly=True,
                               secure=settings.app_origin.startswith('https:'), samesite='strict')
        return {'ok': True}
else:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['localhost', '127.0.0.1', 'testserver'])
    app.add_middleware(CORSMiddleware, allow_origins=['http://localhost:5173', 'http://127.0.0.1:5173'],
                       allow_methods=['GET', 'POST', 'DELETE', 'PUT'], allow_headers=['Content-Type'])


@app.exception_handler(llm_client.ModelError)
async def model_error(_request, exc):
    return JSONResponse({'detail': str(exc)}, status_code=503)


for module in (models, papers, chat, pins, table, draft):
    app.include_router(module.router, prefix='/api')

build = Path(__file__).resolve().parents[1] / 'frontend' / 'dist'
if build.is_dir():
    app.mount('/', StaticFiles(directory=build, html=True))
