import json
import os
from pathlib import Path
from threading import Lock

import httpx
from sqlalchemy import text

from backend.db.database import postgres
from backend.pilot import identity

_encode_lock = Lock()
_session: tuple | None = None

# Same weights and maths as Chroma's MiniLM function (mean-pooled, L2-normalized),
# but without importing ChromaDB: on Render's 512 MB free instance, importing it
# alongside a request could exceed memory and get the worker killed mid-upload.
_MODEL_DIR = Path(os.environ.get('EMBEDDING_CACHE_DIR', Path.home() / '.cache' / 'litflow-embeddings'))
_ARCHIVE_URL = 'https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz'
_MODEL_FILES = ('model.onnx', 'tokenizer.json')


def _ensure_model_files() -> None:
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)
    if all((_MODEL_DIR / name).is_file() and (_MODEL_DIR / name).stat().st_size > 0 for name in _MODEL_FILES):
        return
    import tarfile
    partial = _MODEL_DIR / 'onnx.tar.gz.part'
    with httpx.stream('GET', _ARCHIVE_URL, follow_redirects=True, timeout=300) as response:
        response.raise_for_status()
        with partial.open('wb') as out:
            for chunk in response.iter_bytes(1 << 20):
                out.write(chunk)
    with tarfile.open(partial) as archive:
        for member in archive.getmembers():
            name = Path(member.name).name
            if member.isfile() and name in _MODEL_FILES:
                with archive.extractfile(member) as source, (_MODEL_DIR / name).open('wb') as out:
                    out.write(source.read())
    partial.unlink(missing_ok=True)


def _get_encoder():
    global _session
    if _session is None:
        _ensure_model_files()
        import onnxruntime as ort
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(_MODEL_DIR / 'tokenizer.json'))
        tokenizer.enable_truncation(max_length=512)
        options = ort.SessionOptions()
        options.enable_mem_pattern = False
        session = ort.InferenceSession(str(_MODEL_DIR / 'model.onnx'), sess_options=options,
                                       providers=['CPUExecutionProvider'])
        _session = (tokenizer, session)
    return _session


def release_encoder() -> None:
    """Free the ONNX session after a job so idle memory drops back down."""
    global _session
    import gc
    with _encode_lock:
        _session = None
    gc.collect()


def encode(texts: list[str]) -> list[list[float]]:
    # Serialized by _encode_lock. The session stays cached across the batches of
    # one job (store/store_stream release it when done); keeping it loaded
    # permanently plus a request exceeds Render's 512 MB free-instance limit.
    import numpy as np
    with _encode_lock:
        tokenizer, session = _get_encoder()
        encoded = tokenizer.encode_batch(list(texts))
        width = max(len(item.ids) for item in encoded)
        input_ids = np.zeros((len(encoded), width), dtype=np.int64)
        attention = np.zeros((len(encoded), width), dtype=np.int64)
        token_types = np.zeros((len(encoded), width), dtype=np.int64)
        for row, item in enumerate(encoded):
            input_ids[row, :len(item.ids)] = item.ids
            attention[row, :len(item.attention_mask)] = item.attention_mask
        feed = {}
        if 'input_ids' in (names := {spec.name for spec in session.get_inputs()}):
            feed['input_ids'] = input_ids
        if 'attention_mask' in names:
            feed['attention_mask'] = attention
        if 'token_type_ids' in names:
            feed['token_type_ids'] = token_types
        output = session.run(None, feed)[0]
        mask = attention[:, :, None].astype(np.float32)
        pooled = (output * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1e-9)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        return (pooled / np.maximum(norms, 1e-12)).tolist()


def store(paper_id: str, kind: str, parts: list[tuple[int, str]]):
    schema = identity.get().schema
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {schema}.chunks WHERE paper_id=:paper AND kind=:kind'),
                     {'paper': paper_id, 'kind': kind})
    for offset in range(0, len(parts), 16):
        batch = parts[offset:offset+16]
        vectors = encode([body for _, body in batch])
        rows = [dict(paper=paper_id, kind=kind, idx=offset+i, page=page, body=body,
                     embedding=json.dumps(vectors[i])) for i, (page, body) in enumerate(batch)]
        with postgres().begin() as conn:
            conn.execute(text(f'''INSERT INTO {schema}.chunks VALUES
                (:paper,:kind,:idx,:page,:body,CAST(:embedding AS extensions.vector))
                ON CONFLICT(paper_id,kind,idx) DO UPDATE SET embedding=excluded.embedding,
                page=excluded.page,body=excluded.body'''), rows)
    release_encoder()


def store_stream(paper_id: str, kind: str, parts) -> None:
    """Streaming twin of store(): encodes and inserts in small batches so a whole
    paper's chunks are never materialized at once (Render free memory is tight)."""
    schema = identity.get().schema
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {schema}.chunks WHERE paper_id=:paper AND kind=:kind'),
                     {'paper': paper_id, 'kind': kind})
    batch: list[tuple[int, str]] = []
    idx = 0

    def flush() -> None:
        nonlocal idx
        if not batch:
            return
        vectors = encode([body for _, body in batch])
        rows = [dict(paper=paper_id, kind=kind, idx=idx + i, page=page, body=body,
                     embedding=json.dumps(vectors[i])) for i, (page, body) in enumerate(batch)]
        with postgres().begin() as conn:
            conn.execute(text(f'''INSERT INTO {schema}.chunks VALUES
                (:paper,:kind,:idx,:page,:body,CAST(:embedding AS extensions.vector))
                ON CONFLICT(paper_id,kind,idx) DO UPDATE SET embedding=excluded.embedding,
                page=excluded.page,body=excluded.body'''), rows)
        idx += len(batch)
        batch.clear()

    try:
        for part in parts:
            batch.append(part)
            if len(batch) == 16:
                flush()
        flush()
    finally:
        release_encoder()


def remove(paper_id: str):
    with postgres().begin() as conn:
        conn.execute(text(f'DELETE FROM {identity.get().schema}.chunks WHERE paper_id=:id'), {'id':paper_id})


def nearest(question: str, paper_id: str | None, kind: str, limit: int):
    query = json.dumps(encode([question])[0])
    with postgres().connect() as conn:
        return conn.execute(text(f'''SELECT paper_id, page, body, idx,
            embedding OPERATOR(extensions.<=>) CAST(:query AS extensions.vector) AS distance
            FROM {identity.get().schema}.chunks WHERE kind=:kind
            AND (CAST(:id AS text) IS NULL OR paper_id=:id) ORDER BY distance LIMIT :limit'''),
            {'id':paper_id, 'kind':kind, 'query':query, 'limit':limit}).all()
