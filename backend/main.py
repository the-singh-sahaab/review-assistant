from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.db.database import initialize
from backend.routers import chat, draft, models, papers, pins, table
from backend.services import llm_client


@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize()
    async with llm_client.connection():
        yield


app = FastAPI(title='LitFlow', lifespan=lifespan, docs_url=None, redoc_url=None)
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
