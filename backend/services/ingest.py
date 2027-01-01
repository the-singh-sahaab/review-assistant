"""Background indexing.

Uploads return as soon as the file is stored. Each paper then passes two stages: text, after
which it can be chatted with, and figures. Text always goes first across the whole queue, so
dropping 1,000 PDFs makes the library usable long before the last figure is analysed.
"""
import asyncio
import logging
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from itertools import count
from pathlib import Path
from queue import PriorityQueue
from threading import Lock, Thread

from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from backend.config import settings
from backend.db import database
from backend.db.models import FigureIndex, Paper, now
from backend.services import figure_extractor, keyword_index, llm_client, pdf_processor, vector_store

VERSION = 3  # raise this when stored passages or vectors change shape
TEXT, FIGURES, STOP = 0, 1, -1

log = logging.getLogger(__name__)
_queue: PriorityQueue = PriorityQueue()
_order = count()  # keeps equal priorities first-in, first-out
_active: dict[str, int] = {}
_state_lock = Lock()
_threads: list[Thread] = []
_readers: ProcessPoolExecutor | None = None


class Unreadable(Exception):
    """The PDF itself is the problem; the message is shown to the user."""


def _read(function, paper_id: str):
    path = pdf_processor.path_for(paper_id)
    if _readers:
        # Parsing is CPU-bound and PyMuPDF is not thread-safe: processes give real parallelism
        # and never block the chat requests served by this one.
        return _readers.submit(function, path).result()
    with pdf_processor.pdf_lock:
        return function(path)


def _yield_to_server() -> None:
    """Make this process the one that waits for the CPU, and the one stopped if memory runs out."""
    if hasattr(os, 'nice'):
        os.nice(10)
        with suppress(OSError):
            Path('/proc/self/oom_score_adj').write_text('1000')


def _scan_apart(path: Path) -> tuple[list[dict], list[bytes]]:
    """Find figures in a process of its own that ends with the paper.

    MuPDF holds Python's global lock while it reads a drawing. On a tenth of a CPU that froze
    the whole server for seconds, long enough for the host to fail its health check.
    """
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context('spawn'),
                             initializer=_yield_to_server) as child:
        return child.submit(figure_extractor.scan, path, False).result()


def _update(paper_id: str, **values) -> bool:
    """Return False when the paper was deleted while it was being indexed."""
    with Session(database.workspace()) as db:
        paper = db.get(Paper, paper_id)
        if paper:
            paper.sqlmodel_update(values)
            db.commit()
        return paper is not None


def discard(paper_id: str) -> None:
    vector_store.remove(paper_id)
    if not settings.pilot:
        keyword_index.remove(paper_id)


def index_text(paper_id: str) -> None:
    pages, abstract, heading = _read(pdf_processor.read_text, paper_id)
    if not any(pages):
        raise Unreadable('No readable text. Run OCR on this scan and upload it again.')
    parts = pdf_processor.chunks(pages)
    if not settings.pilot:
        keyword_index.store(paper_id, 'text', parts)
    vector_store.store_text(paper_id, parts)
    if not _update(paper_id, abstract=abstract, indexed_at=now(), index_error=None):
        return discard(paper_id)
    _repair_title(paper_id, heading)


def _repair_title(paper_id: str, heading: str) -> None:
    """Older versions trusted metadata titles such as "22". Real or edited titles are left alone."""
    with Session(database.workspace()) as db:
        paper = db.get(Paper, paper_id)
        if paper and heading and not pdf_processor.usable_title(paper.title):
            paper.title = heading
            db.commit()


def index_figures(paper_id: str) -> None:
    if settings.pilot:
        items, previews = _scan_apart(pdf_processor.path_for(paper_id))
    else:
        items, previews = _read(figure_extractor.scan, paper_id)
    if not settings.pilot:
        keyword_index.store(paper_id, 'figure', [(i['page'], f"{i['caption']} {i['labels']}") for i in items])
    vector_store.store_figures(paper_id, items, previews)
    with Session(database.workspace()) as db:
        paper = db.get(Paper, paper_id)
        if paper:
            db.merge(FigureIndex(paper_id=paper_id, items=items))
            paper.index_version = VERSION
            db.commit()
            return
    discard(paper_id)


def run_stage(paper_id: str, stage: int) -> bool:
    try:
        (index_text if stage == TEXT else index_figures)(paper_id)
        return True
    except Exception as exc:
        if isinstance(exc, Unreadable):
            log.info('Paper %s has no text layer', paper_id)
        else:
            log.exception('Indexing failed for paper %s', paper_id)
        _update(paper_id, index_error=str(exc) if isinstance(exc, (Unreadable, llm_client.ModelError))
                else 'Indexing failed. Retry, or check the server log.' if stage == TEXT
                else 'Text is searchable, but the figures could not be read.')
        return False


def process(paper_id: str) -> None:
    """Index one paper to completion in the current context, without the worker pool."""
    if run_stage(paper_id, TEXT):
        run_stage(paper_id, FIGURES)


_one_at_a_time = asyncio.Semaphore(1)


async def process_in_turn(paper_id: str) -> None:
    """Hosted indexing. A free server has 512 MB, enough to index one paper but not four.

    Waiting here, rather than on a lock inside a thread, keeps threads free for other requests.
    """
    for stage in (TEXT, FIGURES):
        # Waiters are served in order, so every waiting paper gets its text before any figures.
        async with _one_at_a_time:
            if not await run_in_threadpool(run_stage, paper_id, stage):
                return


def _work() -> None:
    while True:
        stage, _, paper_id = _queue.get()
        if stage == STOP:
            return
        with _state_lock:
            _active[paper_id] = stage
        try:
            if run_stage(paper_id, stage) and stage == TEXT:
                enqueue(paper_id, FIGURES)
        except Exception:
            log.exception('Indexing worker recovered from an error')
        finally:
            with _state_lock:
                _active.pop(paper_id, None)


def enqueue(paper_id: str, stage: int = TEXT) -> None:
    _queue.put((stage, next(_order), paper_id))


def start() -> None:
    """Start workers and resume anything unfinished, including libraries from older versions."""
    global _readers
    if settings.pilot or not settings.index_workers:
        return
    # 'spawn' everywhere: forking a process that already holds ONNX threads can deadlock.
    _readers = ProcessPoolExecutor(settings.index_workers, mp_context=multiprocessing.get_context('spawn'))
    for _ in range(settings.index_workers):
        thread = Thread(target=_work, name='indexer', daemon=True)
        thread.start()
        _threads.append(thread)
    if reason := vector_store.problem():
        # Without the models, papers would be marked as finished with their vectors missing.
        log.warning('Indexing waits for the next start. %s', reason)
        return
    with Session(database.workspace()) as db:
        papers = db.exec(select(Paper.id, Paper.index_version).where(Paper.index_error.is_(None))
                         .order_by(Paper.created)).all()
    absent = vector_store.missing([paper_id for paper_id, _ in papers])
    stale = [paper_id for paper_id, version in papers if version < VERSION or paper_id in absent]
    for paper_id in stale:
        enqueue(paper_id)
    if not stale:
        vector_store.drop_unused()


def stop() -> None:
    global _readers
    for _ in _threads:
        _queue.put((STOP, next(_order), ''))
    for thread in _threads:
        thread.join(timeout=10)
    _threads.clear()
    while not _queue.empty():  # unfinished papers resume from the database
        _queue.get_nowait()
    if _readers:
        _readers.shutdown(wait=False, cancel_futures=True)
        _readers = None


def activity() -> dict[str, int]:
    with _state_lock:
        return dict(_active)
