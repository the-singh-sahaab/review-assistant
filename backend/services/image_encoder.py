"""SigLIP image and text embeddings: lets a sentence find a picture without any caption.

SigLIP was chosen over CLIP by measuring caption-to-figure retrieval on 78 figures from real
papers (recall@5 0.60 against 0.29). The 384-pixel version can read smaller details: on 78 figures it
put the right one in the first four 72% of the time, against 56% at 224 pixels. SigLIP 2 did worse (44%).
"""
import hashlib
import io
from functools import lru_cache
from threading import Lock

import httpx
import numpy as np

from backend.config import settings

SOURCE = ('https://huggingface.co/Xenova/siglip-base-patch16-384/resolve/'
          '055b1a29f65a948093690309b082c8732095a39a/')
# Pinned revision and digests: a changed upload must fail loudly, not alter search results.
FILES = {
    'onnx/vision_model_quantized.onnx': '932086de104fbc4113118c43ad7d6b7385b12ddc83d55f71a70b820a639e6cd1',
    'onnx/text_model_quantized.onnx': '365847766c277378445e6b20af375492bc84cb44810b028d22d117f7fad311e4',
    'tokenizer.json': None,
}
SIZE = 384
_lock = Lock()


def _local(name: str):
    return settings.image_model_dir / name.rsplit('/', 1)[-1]


def ready() -> bool:
    return not settings.pilot and all(_local(name).is_file() for name in FILES)


def install() -> None:
    settings.image_model_dir.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        target = _local(name)
        if target.is_file():
            continue
        partial = target.with_suffix('.part')
        checksum = hashlib.sha256()
        with httpx.stream('GET', SOURCE + name, follow_redirects=True, timeout=300) as response:
            response.raise_for_status()
            with partial.open('wb') as out:
                for chunk in response.iter_bytes(1 << 20):
                    checksum.update(chunk)
                    out.write(chunk)
        if digest and checksum.hexdigest() != digest:
            partial.unlink()
            raise RuntimeError(f'{name} did not match its expected checksum.')
        partial.replace(target)


@lru_cache(maxsize=2)
def _session(name: str):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4  # leave cores free for chat while indexing
    return ort.InferenceSession(str(_local(f'onnx/{name}_model_quantized.onnx')), sess_options=options,
                                providers=['CPUExecutionProvider'])


@lru_cache(maxsize=1)
def _tokenizer():
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(_local('tokenizer.json')))
    tokenizer.enable_truncation(64)
    tokenizer.enable_padding(length=64, pad_id=1)
    return tokenizer


def _pixels(data: bytes) -> np.ndarray:
    from PIL import Image
    image = Image.open(io.BytesIO(data)).convert('RGB')
    scale = SIZE / max(image.size)
    image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                         Image.Resampling.BICUBIC)
    # Pad instead of stretching: aspect ratio separates a timeline from a square heatmap.
    canvas = Image.new('RGB', (SIZE, SIZE), 'white')
    canvas.paste(image, ((SIZE - image.width) // 2, (SIZE - image.height) // 2))
    return (np.asarray(canvas, dtype=np.float32) / 127.5 - 1).transpose(2, 0, 1)


def _unit(vectors: np.ndarray) -> list[list[float]]:
    return (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).tolist()


def encode_images(images: list[bytes]) -> list[list[float]]:
    vectors = []
    for start in range(0, len(images), 8):
        batch = np.stack([_pixels(data) for data in images[start:start + 8]])
        with _lock:
            vectors += _unit(_session('vision').run(['pooler_output'], {'pixel_values': batch})[0])
    return vectors


@lru_cache(maxsize=256)
def encode_query(text: str) -> tuple[float, ...]:
    ids = np.array([_tokenizer().encode(text.lower()).ids], dtype=np.int64)
    return tuple(_unit(_session('text').run(['pooler_output'], {'input_ids': ids})[0])[0])
