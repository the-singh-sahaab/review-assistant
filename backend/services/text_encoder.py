"""Text embeddings, always computed on this machine.

The local edition uses EmbeddingGemma through Ollama. On 150 questions written from real papers
it ranked the right passage first 75% of the time in hybrid search, against 67% for MiniLM.

MiniLM (ONNX, on the CPU) remains for the hosted edition, which has 512 MB of memory, and for
setups without Ollama. There, bulk indexing uses the same weights through Ollama when
`all-minilm:l6-v2` is installed; the two agree to ~0.9996 cosine, so they can share a collection.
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
MINILM = 'MiniLM'
# What each model was trained to see before a question and before a passage.
PREFIXES = {'embeddinggemma': ('task: search result | query: ', 'title: none | text: ')}
# Small requests, so a question asked during indexing waits for one of them and not for a whole paper.
REQUEST = 16
# One slow CPU gains nothing from batching: single passages took half the time and memory there.
BATCH = 1 if settings.pilot else 32
WINDOW = 256  # tokens MiniLM was trained on

log = logging.getLogger(__name__)
_lock = Lock()
_session: tuple | None = None
_gpu_retry_at = 0.0
_seen_at: float | None = None


def model_dir() -> Path:
    if folder := os.environ.get('EMBEDDING_CACHE_DIR'):
        return Path(folder)
    # Chroma's own cache location, so earlier installations are reused as they are.
    return Path.home() / '.cache' / 'chroma' / 'onnx_models' / 'all-MiniLM-L6-v2' / 'onnx'


@lru_cache(maxsize=1)
def _http() -> httpx.Client:
    # Shared: creating a client loads TLS certificates, which took 0.4 s, longer than the whole search.
    return httpx.Client(trust_env=False, timeout=120)


def active() -> str:
    """The model in use. Vectors from different models cannot be compared, so each has its own index."""
    from backend.services import llm_client
    return settings.text_model if settings.text_model and llm_client.ollama and not settings.pilot else MINILM


def problem() -> str | None:
    """Why text search cannot run, in words the user can act on."""
    global _seen_at
    from backend.services import llm_client
    model = active()
    if model == MINILM:
        return None if ready() else 'Install the search models first: python -m backend.setup_models'
    if _seen_at is not None and time.monotonic() - _seen_at < 60:
        return None
    try:
        response = _http().get(llm_client.native('/api/tags'), timeout=5).raise_for_status()
        names = {entry['name'] for entry in response.json()['models']}
    except (httpx.HTTPError, ValueError, KeyError):
        return 'Ollama is not running. Start it and try again.'
    if not names & {model, f'{model}:latest'}:
        return f'The search model is missing. Run: ollama pull {model}'
    _seen_at = time.monotonic()
    return None


def ready() -> bool:
    """Whether the built-in MiniLM files are present."""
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


def _ollama(model: str, texts: list[str], keep_alive: str) -> np.ndarray:
    from backend.services import llm_client
    response = _http().post(llm_client.native('/api/embed'), json={
        'model': model, 'input': texts, 'truncate': True, 'keep_alive': keep_alive})
    response.raise_for_status()
    return _unit(np.array(response.json()['embeddings'], dtype=np.float32))


def _with_model(model: str, texts: list[str], *, query: bool) -> np.ndarray:
    from backend.services import llm_client
    prefix = PREFIXES.get(model.split(':')[0], ('', ''))[0 if query else 1]
    texts = [prefix + text for text in texts]
    try:
        return np.concatenate([_ollama(model, texts[start:start + REQUEST], settings.model_keep_alive)
                               for start in range(0, len(texts), REQUEST)])
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        # Never fall back to MiniLM here: its vectors would be meaningless in this model's index.
        raise llm_client.ModelError(f'The search model {model} did not answer. Check that Ollama is running.') from exc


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
        return _ollama(GPU_MODEL, texts, '5m')
    except (httpx.HTTPError, ValueError, KeyError):
        log.info('GPU embeddings unavailable; indexing on the CPU for the next few minutes.')
        _gpu_retry_at = time.monotonic() + 300
        return None


def encode_passages(texts: list[str]) -> np.ndarray:
    if (model := active()) != MINILM:
        return _with_model(model, texts, query=False)
    vectors = _on_gpu(texts) if len(texts) > 4 else None
    return _on_cpu(texts) if vectors is None else vectors


@lru_cache(maxsize=256)
def encode_query(text: str) -> tuple[float, ...]:
    model = active()
    vectors = _on_cpu([text]) if model == MINILM else _with_model(model, [text], query=True)
    return tuple(vectors[0].tolist())
