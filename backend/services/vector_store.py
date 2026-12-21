from functools import lru_cache

from backend.config import settings
from backend.services import pg_vectors


def ready() -> bool:
    if settings.pilot:
        # Hosted mode has no manual install step: the pgvector encoder downloads
        # MiniLM on first use (warmed up at startup in main.py).
        return True
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
    folder = ONNXMiniLM_L6_V2.DOWNLOAD_PATH / 'onnx'
    return all((folder / f).is_file() for f in ('model.onnx', 'tokenizer.json', 'config.json',
                                               'special_tokens_map.json', 'tokenizer_config.json', 'vocab.txt'))


@lru_cache(maxsize=1)
def collection():
    # Local mode only; hosted mode never imports ChromaDB (see pg_vectors).
    import chromadb
    from chromadb.config import Settings
    client = chromadb.PersistentClient(path=str(settings.data_dir / 'vectors'),
                                      settings=Settings(anonymized_telemetry=False))
    return client.get_or_create_collection('paper_chunks')


def index(paper_id: str, parts: list[tuple[int, str]]) -> None:
    if settings.pilot:
        return pg_vectors.store(paper_id, 'text', parts)
    for offset in range(0, len(parts), 64):
        batch = parts[offset:offset + 64]
        collection().add(
            ids=[f'{paper_id}-{offset + i}' for i in range(len(batch))],
            documents=[text for _, text in batch],
            metadatas=[{'paper_id': paper_id, 'page_number': page} for page, _ in batch],
        )


def index_pages(paper_id: str, pages) -> None:
    """Index from page texts without materializing every chunk (hosted path)."""
    from backend.services import pdf_processor
    parts = (part for number, page in pages for part in pdf_processor.chunk_page(number, page))
    if settings.pilot:
        return pg_vectors.store_stream(paper_id, 'text', parts)
    index(paper_id, list(parts))


def delete(paper_id: str) -> None:
    if settings.pilot:
        return pg_vectors.remove(paper_id)
    collection().delete(where={'paper_id': paper_id})


def index_figures(paper_id: str, items: list[dict]) -> None:
    if settings.pilot:
        return pg_vectors.store(paper_id, 'figure', [(item['page'], item['caption']+' '+item['labels'])
                                                      for item in items])
    for offset in range(0, len(items), 32):
        batch = items[offset:offset + 32]
        collection().upsert(
            ids=[f'{paper_id}-fig-{offset + i}' for i in range(len(batch))],
            documents=[(item['caption'] + ' ' + item['labels']).strip() or 'Unlabeled image' for item in batch],
            metadatas=[{'kind': 'figure', 'paper_id': paper_id, 'page_number': item['page'], 'idx': offset + i}
                       for i, item in enumerate(batch)],
        )


def figure_scores(question: str, paper_id: str | None) -> dict[tuple[str, int], float]:
    if settings.pilot:
        return {(r.paper_id, r.idx): 1-r.distance for r in pg_vectors.nearest(question, paper_id, 'figure', 30)}
    where = {'kind': 'figure'}
    if paper_id:
        where = {'$and': [where, {'paper_id': paper_id}]}
    result = collection().query(query_texts=[question], n_results=30, where=where)
    # MiniLM vectors are normalized. Convert squared Euclidean distance to cosine similarity.
    return {(meta['paper_id'], meta['idx']): 1 - distance / 2
            for meta, distance in zip(result['metadatas'][0], result['distances'][0])}


def search(question: str, paper_id: str | None) -> list[tuple[str, int, str]]:
    if settings.pilot:
        return [(r.paper_id, r.page, r.body) for r in pg_vectors.nearest(question, paper_id, 'text', 6)]
    # Older text chunks have no kind field. Exclude only the new figure records.
    where = {'kind': {'$ne': 'figure'}}
    if paper_id:
        where = {'$and': [where, {'paper_id': paper_id}]}
    result = collection().query(query_texts=[question], n_results=6, where=where)
    return [(meta['paper_id'], meta['page_number'], doc)
            for doc, meta in zip(result['documents'][0], result['metadatas'][0])]


if __name__ == '__main__':
    # Explicit, one-time dependency setup. No documents are involved in this step.
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
    ONNXMiniLM_L6_V2()(['LitFlow installation check'])
    print('Local embedding model ready:', ready())
