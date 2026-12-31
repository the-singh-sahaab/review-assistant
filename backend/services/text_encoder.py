"""MiniLM text embeddings, always computed on this machine.

Queries run on the CPU (a few milliseconds, no competition with the chat model for the GPU).
Bulk indexing uses the same weights through Ollama when `all-minilm:l6-v2` is installed; the
two agree to ~0.9996 cosine, so vectors from either can share one collection.
"""
import ctypes
import gc
import logging
import os
import sys
import tarfile
import time
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from threading import Lock

import httpx
import numpy as np

from backend.config import settings

ARCHIVE = 'https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz'
FILES = ('model.onnx', 'tokenizer.json')
GPU_MODEL = 'all-minilm:l6-v2'
# One slow CPU gains nothing from batching: single passages took half the time and memory there.
BATCH = 1 if settings.pilot else 32
WINDOW = 256  # tokens MiniLM was trained on

log = logging.getLogger(__name__)
_lock = Lock()
_session: tuple | None = None
_gpu_retry_at = 0.0


def model_dir() -> Path:
    if folder := os.environ.get('EMBEDDING_CACHE_DIR'):
        return Path(folder)
    # Chroma's own cache location, so earlier installations are reused as they are.
    return Path.home() / '.cache' / 'chroma' / 'onnx_models' / 'all-MiniLM-L6-v2' / 'onnx'


def ready() -> bool:
    return all((model_dir() / name).is_file() and (model_dir() / name).stat().st_size for name in FILES)


def install() -> None:
    if ready():
        return
    folder = model_dir()
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / 'onnx.tar.gz.part'
    with httpx.stream('GET', ARCHIVE, follow_redirects=True, timeout=300) as response:
        response.raise_for_status()
        with partial.open('wb') as out:
            for chunk in response.iter_bytes(1 << 20):
                out.write(chunk)
    with tarfile.open(partial) as archive:
        for member in archive.getmembers():
            name = Path(member.name).name
            if member.isfile() and name in FILES:
                with archive.extractfile(member) as source, (folder / name).open('wb') as out:
                    out.write(source.read())
    partial.unlink(missing_ok=True)


def _load() -> tuple:
    global _session
    if _session is None:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        install()
        tokenizer = Tokenizer.from_file(str(model_dir() / 'tokenizer.json'))
        tokenizer.enable_truncation(max_length=WINDOW)
        tokenizer.no_padding()
        options = ort.SessionOptions()
        options.enable_mem_pattern = False
        if settings.pilot:
            # The arena trades memory for speed, and memory is what a free server lacks.
            options.enable_cpu_mem_arena = False
            options.intra_op_num_threads = 1
        _session = (tokenizer, ort.InferenceSession(str(model_dir() / 'model.onnx'), sess_options=options,
                                                    providers=['CPUExecutionProvider']))
    return _session


def release() -> None:
    """Hosted free tiers have 512 MB: drop the session once a job is done."""
    global _session
    with _lock:
        _session = None
    gc.collect()
    if sys.platform == 'linux':
        # glibc keeps freed memory for itself unless asked; the host counts it as still in use.
        with suppress(OSError, AttributeError):
            ctypes.CDLL(None).malloc_trim(0)


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def _on_cpu(texts: list[str]) -> np.ndarray:
    with _lock:
        tokenizer, session = _load()
        encoded = tokenizer.encode_batch(texts)
        # Similar lengths share a batch, so short passages do not pay for long padding.
        order = sorted(range(len(encoded)), key=lambda i: len(encoded[i].ids))
        vectors = np.zeros((len(encoded), 384), dtype=np.float32)
        for start in range(0, len(order), BATCH):
            rows = order[start:start + BATCH]
            ids = np.zeros((len(rows), max(len(encoded[i].ids) for i in rows)), dtype=np.int64)
            mask = np.zeros_like(ids)
            for row, i in enumerate(rows):
                ids[row, :len(encoded[i].ids)] = encoded[i].ids
                mask[row, :len(encoded[i].ids)] = 1
            hidden = session.run(None, {'input_ids': ids, 'attention_mask': mask,
                                        'token_type_ids': np.zeros_like(ids)})[0]
            vectors[rows] = (hidden * mask[..., None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
    return _unit(vectors)


def _on_gpu(texts: list[str]) -> np.ndarray | None:
    """Return None whenever the accelerator is unavailable; the CPU path always works."""
    global _gpu_retry_at
    from backend.services import llm_client
    if settings.pilot or not llm_client.ollama or time.monotonic() < _gpu_retry_at:
        return None
    # Ollama rejects a whole batch if one passage exceeds the window, so trim to it first.
    with _lock:
        encoded = _load()[0].encode_batch(texts)
    texts = [text[:item.offsets[-2][1]] if len(item.ids) >= WINDOW else text for text, item in zip(texts, encoded)]
    try:
        with httpx.Client(trust_env=False, timeout=60) as client:
            response = client.post(llm_client.native('/api/embed'), json={
                'model': GPU_MODEL, 'input': texts, 'truncate': True, 'keep_alive': '5m'})
            response.raise_for_status()
            return _unit(np.array(response.json()['embeddings'], dtype=np.float32))
    except (httpx.HTTPError, ValueError, KeyError):
        log.info('GPU embeddings unavailable; indexing on the CPU for the next few minutes.')
        _gpu_retry_at = time.monotonic() + 300
        return None


def encode_passages(texts: list[str]) -> np.ndarray:
    vectors = _on_gpu(texts) if len(texts) > 4 else None
    return _on_cpu(texts) if vectors is None else vectors


@lru_cache(maxsize=256)
def encode_query(text: str) -> tuple[float, ...]:
    return tuple(_on_cpu([text])[0].tolist())
