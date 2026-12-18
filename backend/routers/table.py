from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from backend.db.database import DB, require_paper
from backend.db.models import TableCell, TableColumn
from backend.schemas import Cell, Column
from backend.services import comparison, llm_client, table_extractor

router = APIRouter(prefix='/table')


@router.get('')
def get_table(db: DB):
    return comparison.grid(db)


@router.post('/columns')
def add_columns(items: list[Column], db: DB):
    existing = {name.casefold() for name in db.exec(select(TableColumn.name))}
    if not items or len(items) > 16:
        raise HTTPException(422, 'Add 1–16 columns.')
    for item in items:
        if item.name.casefold() not in existing:
            db.add(TableColumn(name=item.name))
            existing.add(item.name.casefold())
    if len(existing) > 16:
        raise HTTPException(422, 'Limit the table to 16 columns.')
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, 'Duplicate column. Refresh and retry.')
    return comparison.grid(db)


@router.delete('/columns/{column_id}')
def remove_column(column_id: int, db: DB):
    column = db.get(TableColumn, column_id)
    if not column:
        raise HTTPException(404, 'Column not found.')
    db.delete(column)
    db.commit()
    return comparison.grid(db)


@router.put('/cells/{paper_id}/{column_id}')
def edit(paper_id: str, column_id: int, cell: Cell, db: DB):
    require_paper(db, paper_id)
    if not db.get(TableColumn, column_id):
        raise HTTPException(404, 'Column not found.')
    db.merge(TableCell(paper_id=paper_id, column_id=column_id, value=cell.value))
    db.commit()
    return comparison.grid(db)


@router.post('/extract/{paper_id}')
async def extract(paper_id: str, db: DB):
    require_paper(db, paper_id)
    table = comparison.grid(db)
    missing = [c for c in table['columns'] if not table['values'][paper_id].get(c.id)]
    model = llm_client.selected(db)
    db.close()  # Don't hold a read transaction open during inference.
    for offset in range(0, len(missing), 6):
        batch = missing[offset:offset + 6]
        result = await table_extractor.extract(paper_id, [c.name for c in batch], model)
        require_paper(db, paper_id)
        for col in batch:
            current = db.get(TableCell, (paper_id, col.id))
            if (not current or not current.value) and db.get(TableColumn, col.id):
                db.merge(TableCell(paper_id=paper_id, column_id=col.id, value=result[col.name]))
        db.commit()
    return comparison.grid(db)


@router.get('/export/{fmt}')
def export(fmt: Literal['csv', 'md', 'tex'], db: DB):
    return Response(comparison.export_rows(db, fmt), media_type='text/csv' if fmt == 'csv' else 'text/plain',
                    headers={'Content-Disposition': f'attachment; filename="comparison.{fmt}"'})
