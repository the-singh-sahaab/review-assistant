import json

from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from backend.db.database import DB
from backend.db.models import ModelPreference
from backend.config import settings
from backend.schemas import ModelSelection
from backend.services import image_encoder, llm_client, text_encoder, vector_store

router = APIRouter()


async def describe(model: str) -> dict:
    problem = await run_in_threadpool(vector_store.problem)
    return {**await llm_client.status(model), 'embeddings': not problem, 'search_model': text_encoder.active(),
            'search_problem': problem, 'images': image_encoder.ready()}


@router.get('/health')
async def health(db: DB):
    return await describe(llm_client.selected(db))


@router.put('/model')
async def select_model(choice: ModelSelection, db: DB, background: BackgroundTasks):
    status = await describe(choice.model)
    if status['state'] == 'offline':
        raise HTTPException(503, 'Local model server offline. Check the connection and try again.')
    if status['state'] != 'connected':
        raise HTTPException(422, 'Select an installed local model. Refresh the list and try again.')
    db.merge(ModelPreference(server=llm_client.server, name=status['model']))
    db.commit()
    background.add_task(llm_client.preload, status['model'])
    return status


@router.post('/model/install')
async def install_model(choice: ModelSelection):
    if settings.pilot or not llm_client.ollama or choice.model not in llm_client.downloads:
        raise HTTPException(422, 'Choose a supported Ollama download.')

    async def events():
        async for event in llm_client.install(choice.model):
            yield f'data: {json.dumps(event)}\n\n'

    return StreamingResponse(events(), media_type='text/event-stream')
