"""Embedding storage and nearest-neighbour search.

Local mode uses ChromaDB (HNSW). All paper text shares ONE collection, scoped by paper_id.
Figures live beside it only because SigLIP vectors have a different size and meaning.
Hosted mode delegates to pgvector.
"""
from functools import lru_cache, wraps
from threading import RLock

from backend.config import settings
from backend.services import image_encoder, pg_vectors, text_encoder

Hit = tuple[str, int, int, str]  # paper_id, idx, page, body


def ready() -> bool:
    # Hosted mode downloads MiniLM at startup instead of requiring a setup step.
    return settings.pilot or text_encoder.ready()


_opening = RLock()


def _shared(build):
    """Build once, even when several indexing workers ask first at the same moment.

    lru_cache alone lets them all run `build`, and Chroma fails if a folder is opened twice at once.
    """
    cached = lru_cache(maxsize=1)(build)

    @wraps(build)
    def get():
        with _opening:
            return cached()

    get.cache_clear = cached.cache_clear
    return get


@_shared
def client():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(settings.data_dir / 'vectors'),
                                     settings=Settings(anonymized_telemetry=False))


@_shared
def collection():
    return client().get_or_create_collection('paper_chunks')


@_shared
def figures():
    return client().get_or_create_collection('paper_figures', metadata={'hnsw:space': 'cosine'})


def _where(paper_id: str | None) -> dict | None:
    return {'paper_id': paper_id} if paper_id else None


def store_text(paper_id: str, parts: list[tuple[int, str]]) -> None:
    if settings.pilot:
        return pg_vectors.store(paper_id, 'text', parts)
    collection().delete(where=_where(paper_id))
    for offset in range(0, len(parts), 128):
        batch = parts[offset:offset + 128]
        texts = [body for _, body in batch]
        collection().add(
            ids=[f'{paper_id}-{offset + i}' for i in range(len(batch))],
            embeddings=text_encoder.encode_passages(texts), documents=texts,
            metadatas=[{'paper_id': paper_id, 'page_number': page, 'idx': offset + i}
                       for i, (page, _) in enumerate(batch)])


def store_figures(paper_id: str, items: list[dict], previews: list[bytes]) -> None:
    if settings.pilot:
        # No image encoder on small hosts: captions and labels are searched as text.
        return pg_vectors.store(paper_id, 'figure', [(i['page'], f"{i['caption']} {i['labels']}") for i in items])
    figures().delete(where=_where(paper_id))
    if items and image_encoder.ready():
        figures().add(ids=[f'{paper_id}-{i}' for i in range(len(items))],
                      embeddings=image_encoder.encode_images(previews),
                      metadatas=[{'paper_id': paper_id, 'idx': i} for i in range(len(items))])


def remove(paper_id: str) -> None:
    if settings.pilot:
        return pg_vectors.remove(paper_id)
    collection().delete(where=_where(paper_id))
    figures().delete(where=_where(paper_id))


def nearest(question: str, paper_id: str | None, limit: int) -> list[Hit]:
    if settings.pilot:
        return [(r.paper_id, r.idx, r.page, r.body) for r in pg_vectors.nearest(question, paper_id, 'text', limit)]
    result = collection().query(query_embeddings=[list(text_encoder.encode_query(question))], n_results=limit,
                                where=_where(paper_id), include=['documents', 'metadatas'])
    return [(meta['paper_id'], meta.get('idx', -1), meta['page_number'], body)
            for body, meta in zip(result['documents'][0], result['metadatas'][0])]


def nearest_figures(description: str, paper_id: str | None, limit: int) -> dict[tuple[str, int], float]:
    """Similarity of each figure's pixels to a description. Empty without an image encoder."""
    if not image_encoder.ready():
        return {}
    result = figures().query(query_embeddings=[list(image_encoder.encode_query(description))], n_results=limit,
                             where=_where(paper_id), include=['metadatas', 'distances'])
    return {(meta['paper_id'], meta['idx']): 1 - distance
            for meta, distance in zip(result['metadatas'][0], result['distances'][0])}
