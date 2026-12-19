import json
from functools import lru_cache
from threading import Lock

from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
from sqlalchemy import text

from backend.db.database import postgres
from backend.pilot import identity

_encode_lock = Lock()


@lru_cache(maxsize=1)
def encoder():
    return ONNXMiniLM_L6_V2()


def encode(texts: list[str]):
    # The worker handles uploads and figure indexing on its thread pool; keep the
    # tokenizer/ONNX invocation one at a time.
    with _encode_lock:
        return encoder()(texts)


def store(paper_id: str, kind: str, parts: list[tuple[int, str]]):
    schema = identity.get().schema
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {schema}.chunks WHERE paper_id=:paper AND kind=:kind'),
                     {'paper': paper_id, 'kind': kind})
    for offset in range(0, len(parts), 32):
        batch = parts[offset:offset+32]
        vectors = encode([body for _, body in batch])
        rows = [dict(paper=paper_id, kind=kind, idx=offset+i, page=page, body=body,
                     embedding=json.dumps(vectors[i].tolist())) for i, (page, body) in enumerate(batch)]
        with postgres().begin() as conn:
            conn.execute(text(f'''INSERT INTO {schema}.chunks VALUES
                (:paper,:kind,:idx,:page,:body,CAST(:embedding AS extensions.vector))
                ON CONFLICT(paper_id,kind,idx) DO UPDATE SET embedding=excluded.embedding,
                page=excluded.page,body=excluded.body'''), rows)


def remove(paper_id: str):
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {identity.get().schema}.chunks WHERE paper_id=:id'), {'id':paper_id})


def nearest(question: str, paper_id: str | None, kind: str, limit: int):
    query = json.dumps(encode([question])[0].tolist())
    with postgres().connect() as conn:
        return conn.execute(text(f'''SELECT paper_id, page, body, idx,
            embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector) AS distance
            FROM {identity.get().schema}.chunks WHERE kind=:kind
            AND (CAST(:id AS text) IS NULL OR paper_id=:id) ORDER BY distance LIMIT :limit'''),
            {'id':paper_id, 'kind':kind, 'query':query, 'limit':limit}).all()
