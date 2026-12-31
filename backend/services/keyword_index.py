"""BM25 keyword search in SQLite FTS5.

Embeddings blur exact terms: acronyms, gene names, dataset names, "Table 3". BM25 finds
those, and SQLite already ships it, so hybrid search needs no extra service.
"""
import re

from sqlalchemy import text

from backend.db import database

STOP = set('''a about across all an and any are as at be been between both but by can could describe did do does
    each every explain find for from give had has have how i if in into is it its me more most my of on or our
    paper papers pdf please research say shall she should show some study studies such tell than that the their
    them there these they this those through to us use used using was we were what when where which who why will
    with would you your'''.split())


def terms(question: str) -> list[str]:
    words = re.findall(r'\w+', question.casefold())
    return list(dict.fromkeys(w for w in words if w not in STOP and (len(w) > 1 or w.isdigit())))[:24]


def store(paper_id: str, kind: str, parts: list[tuple[int, str]]) -> None:
    with database.engine.begin() as db:
        db.execute(text('DELETE FROM passages WHERE paper_id=:paper AND kind=:kind'), {'paper': paper_id, 'kind': kind})
        if parts:
            db.execute(text('INSERT INTO passages(body, paper_id, kind, idx, page) VALUES (:body,:paper,:kind,:idx,:page)'),
                       [{'body': body, 'paper': paper_id, 'kind': kind, 'idx': i, 'page': page}
                        for i, (page, body) in enumerate(parts)])


def remove(paper_id: str) -> None:
    with database.engine.begin() as db:
        db.execute(text('DELETE FROM passages WHERE paper_id=:paper'), {'paper': paper_id})


def search(question: str, paper_id: str | None, kind: str, limit: int) -> list[tuple[str, int, int, str]]:
    """Return (paper_id, idx, page, body), best first."""
    words = terms(question)
    if not words:
        return []
    # Quoting each term keeps user input from being read as FTS5 query syntax.
    match = ' OR '.join(f'"{word}"' for word in words)
    scope = 'AND paper_id=:paper' if paper_id else ''
    with database.engine.connect() as db:
        rows = db.execute(text(f'''SELECT paper_id, idx, page, body FROM passages
            WHERE passages MATCH :match AND kind=:kind {scope} ORDER BY rank LIMIT :limit'''),
            {'match': match, 'kind': kind, 'paper': paper_id, 'limit': limit}).all()
    return [tuple(row) for row in rows]
