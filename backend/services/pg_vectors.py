"""Hosted storage: the same operations as ChromaDB + FTS5, on Postgres with pgvector."""
import json

from sqlalchemy import text

from backend.db.database import postgres
from backend.pilot import identity
from backend.services import text_encoder


def store(paper_id: str, kind: str, parts: list[tuple[int, str]]) -> None:
    schema = identity.get().schema
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {schema}.chunks WHERE paper_id=:paper AND kind=:kind'),
                     {'paper': paper_id, 'kind': kind})
    try:
        # Saving as it goes keeps vectors from piling up inside a 512 MB instance.
        for offset in range(0, len(parts), 16):
            batch = parts[offset:offset + 16]
            vectors = text_encoder.encode_passages([body for _, body in batch])
            rows = [dict(paper=paper_id, kind=kind, idx=offset + i, page=page, body=body,
                         embedding=json.dumps(vectors[i].tolist())) for i, (page, body) in enumerate(batch)]
            with postgres().begin() as conn:
                conn.execute(text(f'''INSERT INTO {schema}.chunks VALUES
                    (:paper,:kind,:idx,:page,:body,CAST(:embedding AS extensions.vector))
                    ON CONFLICT(paper_id,kind,idx) DO UPDATE SET embedding=excluded.embedding,
                    page=excluded.page,body=excluded.body'''), rows)
    finally:
        text_encoder.release()


def remove(paper_id: str) -> None:
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {identity.get().schema}.chunks WHERE paper_id=:id'), {'id': paper_id})


def nearest(question: str, paper_id: str | None, kind: str, limit: int):
    query = json.dumps(text_encoder.encode_query(question))
    with postgres().connect() as conn:
        return conn.execute(text(f'''SELECT paper_id, idx, page, body,
            embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector) AS distance
            FROM {identity.get().schema}.chunks WHERE kind=:kind
            AND (CAST(:id AS text) IS NULL OR paper_id=:id) ORDER BY distance LIMIT :limit'''),
            {'id': paper_id, 'kind': kind, 'query': query, 'limit': limit}).all()


def keywords(words: list[str], paper_id: str | None, kind: str, limit: int):
    with postgres().connect() as conn:
        return conn.execute(text(f'''SELECT paper_id, idx, page, body FROM {identity.get().schema}.chunks,
            to_tsquery('english', :match) AS query
            WHERE to_tsvector('english', body) @@ query AND kind=:kind
            AND (CAST(:id AS text) IS NULL OR paper_id=:id)
            ORDER BY ts_rank_cd(to_tsvector('english', body), query) DESC LIMIT :limit'''),
            {'match': ' | '.join(words), 'id': paper_id, 'kind': kind, 'limit': limit}).all()
