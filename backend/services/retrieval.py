"""Hybrid passage retrieval.

Meaning (HNSW over MiniLM vectors) and wording (BM25) fail on different questions, so both
run and Reciprocal Rank Fusion merges them. RRF needs only ranks, which avoids calibrating
two unrelated score scales. No model is called here, so a search takes milliseconds.
"""
import re
from collections import Counter, defaultdict

from backend.config import settings
from backend.db.models import Paper
from backend.services import keyword_index, pg_vectors, vector_store
from backend.services.vector_store import Hit

RRF_K = 60  # standard constant: damps the advantage of a single first place


def fuse(*rankings: list[Hit]) -> list[Hit]:
    scores: dict[tuple, float] = defaultdict(float)
    hits = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking):
            key = hit[:2]
            scores[key] += 1 / (RRF_K + rank)
            hits[key] = hit
    return [hits[key] for key in sorted(scores, key=scores.get, reverse=True)]


def by_keyword(question: str, paper_id: str | None, kind: str, limit: int) -> list[Hit]:
    if not settings.pilot:
        return keyword_index.search(question, paper_id, kind, limit)
    words = keyword_index.terms(question)
    return [tuple(row) for row in pg_vectors.keywords(words, paper_id, kind, limit)] if words else []


def candidates(question: str, paper_id: str | None, limit: int) -> list[Hit]:
    return fuse(vector_store.nearest(question, paper_id, limit),
                by_keyword(question, paper_id, 'text', limit))


def search(question: str, paper_id: str | None, *, limit: int = 7) -> list[Hit]:
    """Best passages. Library-wide, one paper may fill only two places, so answers compare sources."""
    found = candidates(question, paper_id, 30)
    if paper_id:
        return found[:limit]
    taken = Counter()
    kept = []
    for hit in found:
        if taken[hit[0]] < 2 and len(kept) < limit:
            taken[hit[0]] += 1
            kept.append(hit)
    return kept


def across_time(question: str, papers: dict[str, Paper], *, limit: int = 10) -> list[Hit]:
    """Best passages spread over the whole period, oldest first.

    Plain top-k clusters in whichever years wrote most about a topic. Splitting the matching
    years into eras and taking turns between them keeps early work visible.
    """
    dated = [hit for hit in candidates(question, None, 80) if hit[0] in papers and papers[hit[0]].year]
    years = sorted({papers[hit[0]].year for hit in dated})
    if not years:
        return []
    eras = min(5, len(years))
    era_of = {year: i * eras // len(years) for i, year in enumerate(years)}
    queues: dict[int, list[Hit]] = defaultdict(list)
    taken = Counter()
    for hit in dated:
        if taken[hit[0]] < 2:
            taken[hit[0]] += 1
            queues[era_of[papers[hit[0]].year]].append(hit)
    kept = []
    for turn in range(limit):
        for era in range(eras):
            if turn < len(queues[era]) and len(kept) < limit:
                kept.append(queues[era][turn])
    return sorted(kept, key=lambda hit: (papers[hit[0]].year, hit[0], hit[2]))


def with_context(question: str, previous: str | None) -> str:
    """Let short follow-ups ("what about its limits?") search with the topic they refer to."""
    refers_back = re.search(r'\b(it|its|they|them|their|that|those|this|these|he|she|more|else|also)\b', question, re.I)
    if previous and len(keyword_index.terms(question)) <= 4 and refers_back:
        return f'{previous} {question}'
    return question
