from fastapi import APIRouter, HTTPException
from sqlmodel import select

from backend.db.database import DB, require_paper
from backend.db.models import Pin
from backend.schemas import Note

router = APIRouter(prefix='/pins')


@router.get('')
def list_pins(db: DB):
    return db.exec(select(Pin).order_by(Pin.created.desc())).all()


def find(db: DB, pin_id: str) -> Pin:
    pin = db.get(Pin, pin_id)
    if not pin:
        raise HTTPException(404, 'Pin not found.')
    return pin


@router.post('', status_code=201)
@router.put('/{pin_id}')
def save(note: Note, db: DB, pin_id: str | None = None):
    if note.paper_id is not None:
        require_paper(db, note.paper_id)
    pin = find(db, pin_id) if pin_id else Pin()
    pin.sqlmodel_update(note.model_dump())
    db.add(pin)
    db.commit()
    return pin


@router.delete('/{pin_id}', status_code=204)
def remove(pin_id: str, db: DB):
    db.delete(find(db, pin_id))
    db.commit()
