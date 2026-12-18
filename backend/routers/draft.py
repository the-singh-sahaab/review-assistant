from fastapi import APIRouter, HTTPException

from backend.db.database import DB
from backend.schemas import DraftRequest
from backend.services import llm_client, synthesizer

router = APIRouter(prefix='/draft')


@router.post('')
async def generate(request: DraftRequest, db: DB):
    records, pins = synthesizer.outline(db)
    model = llm_client.selected(db)
    db.close()
    if not records:
        raise HTTPException(422, 'Upload a paper first.')
    return {'draft': await synthesizer.synthesize(records, pins, request.focus, model)}
