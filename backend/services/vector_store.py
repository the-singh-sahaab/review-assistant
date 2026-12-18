from functools import lru_cache

import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2

from backend.config import settings


def ready() -> bool:
    folder = ONNXMiniLM_L6_V2.DOWNLOAD_PATH / 'onnx'
    return all((folder / f).is_file() for f in ('model.onnx', 'tokenizer.json', 'config.json',
                                               'special_tokens_map.json', 'tokenizer_config.json', 'vocab.txt'))


@lru_cache(maxsize=1)
def collection():
    client = chromadb.PersistentClient(path=str(settings.data_dir / 'vectors'),
                                      settings=Settings(anonymized_telemetry=False))
    return client.get_or_create_collection('paper_chunks')


def index(paper_id: str, parts: list[tuple[int, str]]) -> None:
    for offset in range(0, len(parts), 64):
        batch = parts[offset:offset + 64]
        collection().add(
            ids=[f'{paper_id}-{offset + i}' for i in range(len(batch))],
            documents=[text for _, text in batch],
            metadatas=[{'paper_id': paper_id, 'page_number': page} for page, _ in batch],
        )


def delete(paper_id: str) -> None:
    collection().delete(where={'paper_id': paper_id})


def index_figures(paper_id: str, items: list[dict]) -> None:
    for offset in range(0, len(items), 32):
        batch = items[offset:offset + 32]
        collection().upsert(
            ids=[f'{paper_id}-fig-{offset + i}' for i in range(len(batch))],
            documents=[(item['caption'] + ' ' + item['labels']).strip() or 'Unlabeled image' for item in batch],
            metadatas=[{'kind': 'figure', 'paper_id': paper_id, 'page_number': item['page'], 'idx': offset + i}
                       for i, item in enumerate(batch)],
        )


def figure_scores(question: str, paper_id: str | None) -> dict[tuple[str, int], float]:
    where = {'kind': 'figure'}
    if paper_id:
        where = {'$and': [where, {'paper_id': paper_id}]}
    result = collection().query(query_texts=[question], n_results=30, where=where)
    # MiniLM vectors are normalized. Convert squared Euclidean distance to cosine similarity.
    return {(meta['paper_id'], meta['idx']): 1 - distance / 2
            for meta, distance in zip(result['metadatas'][0], result['distances'][0])}


def search(question: str, paper_id: str | None) -> list[tuple[str, int, str]]:
    # Older text chunks have no kind field. Exclude only the new figure records.
    where = {'kind': {'$ne': 'figure'}}
    if paper_id:
        where = {'$and': [where, {'paper_id': paper_id}]}
    result = collection().query(query_texts=[question], n_results=6, where=where)
    return [(meta['paper_id'], meta['page_number'], doc)
            for doc, meta in zip(result['documents'][0], result['metadatas'][0])]


if __name__ == '__main__':
    # Explicit, one-time dependency setup. No documents are involved in this step.
    ONNXMiniLM_L6_V2()(['LitFlow installation check'])
    print('Local embedding model ready:', ready())
