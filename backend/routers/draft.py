import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.db.database import DB
from backend.db.models import ReviewDraft
from backend.schemas import DraftRequest
from backend.services import llm_client, synthesizer

router = APIRouter(prefix='/draft')


class SavedDraft(BaseModel):
    content: str = Field(max_length=250000)


@router.get('')
def read(db: DB):
    return db.get(ReviewDraft, 1) or SavedDraft(content='')


@router.put('')
def save(body: SavedDraft, db: DB):
    db.merge(ReviewDraft(content=body.content))
    db.commit()
    return body


@router.post('')
async def generate(request: DraftRequest, db: DB):
    records, pins = synthesizer.outline(db)
    model = llm_client.selected(db)
    db.close()
    if not records:
        raise HTTPException(422, 'Upload a paper first.')

    async def events():
        try:
            async for event in synthesizer.synthesize(records, pins, request.focus, model):
                yield f'data: {json.dumps(event)}\n\n'
            yield 'data: {"done": true}\n\n'
        except llm_client.ModelError as exc:
            yield f'data: {json.dumps({"error": str(exc)})}\n\n'

    return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store'})
