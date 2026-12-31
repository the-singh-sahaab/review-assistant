from hashlib import sha256

import pymupdf
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.exc import IntegrityError
from sqlmodel import case, func, select

from backend.db.database import DB, chronological, require_paper
from backend.db.models import FigureIndex, Paper
from backend.schemas import Metadata, PaperOut
from backend.config import settings
from backend.pilot import storage
from backend.services import figure_extractor, ingest, pdf_processor, vector_store

router = APIRouter(prefix='/papers')
MAX_BYTES = 50 * 1024 * 1024


@router.get('', response_model=list[PaperOut])
def papers(db: DB):
    return chronological(db)


@router.get('/progress')
def progress(db: DB):
    """Small summary to poll while indexing, instead of refetching the whole library."""
    indexed, finished, failed = (func.count(column) for column in (
        case((Paper.indexed_at.is_not(None) & Paper.index_error.is_(None), 1)),
        case((Paper.index_version > 0, 1)), Paper.index_error))
    total, indexed, finished, failed = db.exec(select(func.count(Paper.id), indexed, finished, failed)).one()
    stages = ingest.activity()
    titles = {key: title for key, title in db.exec(select(Paper.id, Paper.title).where(Paper.id.in_(stages)))} if stages else {}
    return {'total': total, 'searchable': indexed, 'ready': finished, 'failed': failed,
            'active': [{'title': titles.get(key, ''), 'stage': 'figures' if stage else 'text'}
                       for key, stage in stages.items()]}


def schedule(paper_id: str, background: BackgroundTasks) -> None:
    if settings.pilot:
        # Runs after the response, still inside the caller's authenticated workspace.
        background.add_task(ingest.process_in_turn, paper_id)
    elif not settings.index_workers:
        background.add_task(ingest.process, paper_id)
    else:
        ingest.enqueue(paper_id)


@router.post('', status_code=201, response_model=PaperOut)
def upload(file: UploadFile, db: DB, background: BackgroundTasks):
    data = file.file.read(MAX_BYTES + 1)
    filename = (file.filename or '').replace('\\', '/').split('/')[-1].strip() or None
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'PDF exceeds the 50 MB limit.')
    if not vector_store.ready():
        raise HTTPException(503, 'Install the search models first: python -m backend.setup_models')
    digest = sha256(data).hexdigest()
    if db.exec(select(Paper.id).where(Paper.digest == digest)).first():
        raise HTTPException(409, 'This PDF is already in your library.')
    try:
        metadata, pages = pdf_processor.inspect(data, filename or 'Untitled')
    except (ValueError, pymupdf.FileDataError, RuntimeError) as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else 'Cannot read this PDF.')
    paper = Paper(**metadata.model_dump(), filename=filename, pages=pages, digest=digest)
    path = pdf_processor.path_for(paper.id, fetch=False)
    try:
        if settings.pilot:
            storage('POST', paper.id, data)
        else:
            path.write_bytes(data)
        db.add(paper)
        db.commit()
    except Exception as exc:
        db.rollback()
        path.unlink(missing_ok=True)
        if settings.pilot:
            storage('DELETE', paper.id)
        if isinstance(exc, IntegrityError):  # the same file arrived twice in parallel
            raise HTTPException(409, 'This PDF is already in your library.') from exc
        raise HTTPException(500, 'Could not store this paper. Check disk space and storage settings.') from exc
    schedule(paper.id, background)
    return paper


@router.post('/{paper_id}/reindex', response_model=PaperOut)
def reindex(paper_id: str, db: DB, background: BackgroundTasks):
    paper = require_paper(db, paper_id)
    paper.sqlmodel_update({'indexed_at': None, 'index_error': None, 'index_version': 0})
    db.commit()
    schedule(paper.id, background)
    return paper


@router.put('/{paper_id}', response_model=PaperOut)
def update(paper_id: str, metadata: Metadata, db: DB):
    paper = require_paper(db, paper_id)
    paper.sqlmodel_update(metadata.model_dump())
    db.commit()
    return paper


@router.get('/{paper_id}/pdf')
def pdf(paper_id: str, db: DB):
    paper = require_paper(db, paper_id)
    return FileResponse(pdf_processor.path_for(paper.id), media_type='application/pdf',
                        headers={'Content-Disposition': 'inline'})


@router.get('/{paper_id}/figures/{index}')
def figure(paper_id: str, index: int, db: DB, original: bool = False):
    catalog = db.get(FigureIndex, paper_id)
    if not catalog or not 0 <= index < len(catalog.items):
        raise HTTPException(404, 'Figure not found.')
    item = catalog.items[index]
    data, mime, ext = figure_extractor.export(paper_id, item, original)
    filename = f'figure-{index + 1}-page-{item["page"]}.{ext}'
    disposition = 'attachment' if original else 'inline'
    return Response(data, media_type=mime, headers={'Cache-Control': 'private, max-age=3600',
                    'Content-Disposition': f'{disposition}; filename="{filename}"'})


@router.delete('/{paper_id}', status_code=204)
def remove(paper_id: str, db: DB):
    paper = require_paper(db, paper_id)
    if settings.pilot:
        storage('DELETE', paper.id)
    # Remove the row first: an indexer that is mid-way sees it missing and cleans up after itself.
    db.delete(paper)
    db.commit()
    ingest.discard(paper_id)
    pdf_processor.path_for(paper_id, fetch=False).unlink(missing_ok=True)
