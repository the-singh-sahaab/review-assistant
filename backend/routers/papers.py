import logging
from hashlib import sha256
from threading import Lock

import pymupdf
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import Session, select

from backend.db.database import DB, chronological, require_paper, workspace
from backend.db.models import FigureIndex, Paper, now
from backend.schemas import Metadata
from backend.config import settings
from backend.pilot import storage
from backend.services import figure_extractor, pdf_processor, vector_store

router = APIRouter(prefix='/papers')
write_lock = Lock()
MAX_BYTES = 50 * 1024 * 1024


@router.get('')
def papers(db: DB):
    return db.exec(select(Paper).order_by(Paper.created.desc())).all()


@router.get('/timeline')
def timeline(db: DB):
    return chronological(db)


def _index_paper(paper_id: str) -> None:
    # Runs after the upload response: the paper is already stored, so a failure
    # here only leaves it unindexed (logged) instead of breaking the upload.
    try:
        vector_store.index_pages(paper_id, pdf_processor.iter_page_texts(paper_id))
        with Session(workspace()) as db:
            paper = db.get(Paper, paper_id)
            if paper is not None:
                paper.indexed_at = now()
                db.add(paper)
                db.commit()
    except Exception:
        logging.exception('Indexing failed for paper %s', paper_id)


@router.post('', status_code=201)
def upload(file: UploadFile, db: DB, background: BackgroundTasks):
    data = file.file.read(MAX_BYTES + 1)
    filename = (file.filename or '').replace('\\', '/').split('/')[-1].strip() or None
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'PDF exceeds the 50 MB limit.')
    try:
        metadata, pages = pdf_processor.parse_pdf(data, filename or 'Untitled')
    except (ValueError, pymupdf.FileDataError, RuntimeError) as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else 'Cannot read this PDF.')
    if not vector_store.ready():
        raise HTTPException(503, 'Install embeddings first: python -m backend.services.vector_store')
    digest = sha256(data).hexdigest()
    with write_lock:
        if db.exec(select(Paper).where(Paper.digest == digest)).first():
            raise HTTPException(409, 'This PDF is already in your library.')
        paper = Paper(**metadata.model_dump(), filename=filename, pages=len(pages), digest=digest)
        path = pdf_processor.path_for(paper.id, fetch=False)
        stored = False
        try:
            if settings.pilot:
                storage('POST', paper.id, data)
                stored = True
                db.add(paper)
                db.commit()
                del data  # release upload bytes before encoding (peak memory)
                background.add_task(_index_paper, paper.id)
            else:
                path.write_bytes(data)
                vector_store.index(paper.id, pdf_processor.chunks(pages))
                paper.indexed_at = now()
                db.add(paper)
                db.commit()
        except Exception as exc:
            db.rollback()
            path.unlink(missing_ok=True)
            vector_store.delete(paper.id)
            if stored:
                storage('DELETE', paper.id)
            raise HTTPException(500, 'Could not index this paper. Check storage and embeddings.') from exc
    return paper


@router.post('/{paper_id}/reindex')
def reindex(paper_id: str, db: DB, background: BackgroundTasks):
    paper = require_paper(db, paper_id)
    paper.indexed_at = None
    db.commit()
    background.add_task(_index_paper, paper.id)
    return paper


@router.put('/{paper_id}')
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
    return Response(data, media_type=mime, headers={'Cache-Control': 'private, no-store',
                    'Content-Disposition': f'{disposition}; filename="{filename}"'})


@router.delete('/{paper_id}', status_code=204)
def remove(paper_id: str, db: DB):
    with write_lock:
        paper = require_paper(db, paper_id)
        if settings.pilot:
            storage('DELETE', paper.id)
        vector_store.delete(paper.id)
        db.delete(paper)
        db.commit()
        pdf_processor.path_for(paper.id, fetch=False).unlink(missing_ok=True)
