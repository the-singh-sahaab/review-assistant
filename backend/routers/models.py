import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend.db.database import DB
from backend.db.models import ModelPreference
from backend.config import settings
from backend.schemas import ModelSelection
from backend.services import llm_client, vector_store

router = APIRouter()


@router.get('/health')
async def health(db: DB):
    return {**await llm_client.status(llm_client.selected(db)), 'embeddings': vector_store.ready()}


@router.put('/model')
async def select_model(choice: ModelSelection, db: DB):
    status = await llm_client.status(choice.model)
    if status['state'] == 'offline':
        raise HTTPException(503, 'Local model server offline. Check the connection and try again.')
    if status['state'] != 'connected':
        raise HTTPException(422, 'Select an installed local model. Refresh the list and try again.')
    db.merge(ModelPreference(server=llm_client.server, name=status['model']))
    db.commit()
    return {**status, 'embeddings': vector_store.ready()}


@router.post('/model/install')
async def install_model(choice: ModelSelection):
    if settings.pilot or not llm_client.ollama or choice.model not in llm_client.downloads:
        raise HTTPException(422, 'Choose a supported Ollama download.')

    async def events():
        async for event in llm_client.install(choice.model):
            yield f'data: {json.dumps(event)}\n\n'

    return StreamingResponse(events(), media_type='text/event-stream')
