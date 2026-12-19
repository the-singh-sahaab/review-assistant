from fastapi import APIRouter, HTTPException

from backend.db.database import DB
from backend.db.models import ReviewDraft
from pydantic import BaseModel, Field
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
    return {'draft': await synthesizer.synthesize(records, pins, request.focus, model)}
