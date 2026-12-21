"""Where candidates come from. Every backend returns the same thing, so the assistant never notices."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache, partial
from typing import Protocol

from niryat_api.search.embedding import Embedder
from niryat_api.search.lexical import Bm25
from niryat_api.search.spelling import repair
from niryat_api.search.vectors import VectorStore


@dataclass(frozen=True, slots=True)
class Candidate:
    id: str
    score: float
    lexical_rank: int | None = None
    dense_rank: int | None = None


class CandidateSource(Protocol):
    async def corrected(self, query: str) -> str:
        """The query without typing mistakes."""
        ...

    async def candidates(self, query: str, limit: int) -> list[Candidate]: ...


def fuse(lexical: Sequence[str], dense: Sequence[str], *, k: int = 60) -> list[Candidate]:
    """Reciprocal rank fusion: ``sum(1 / (k + rank))``.

    BM25 scores and cosine similarities live on different scales. Ranks do not, so nothing needs tuning.
    """
    lexical_rank = {id_: rank for rank, id_ in enumerate(lexical, start=1)}
    dense_rank = {id_: rank for rank, id_ in enumerate(dense, start=1)}
    fused = [
        Candidate(
            id_,
            sum(1 / (k + ranks[id_]) for ranks in (lexical_rank, dense_rank) if id_ in ranks),
            lexical_rank.get(id_),
            dense_rank.get(id_),
        )
        for id_ in {**lexical_rank, **dense_rank}
    ]
    return sorted(fused, key=lambda c: (-c.score, c.id))


class LocalSource:
    """BM25 and a vector store in the memory of this process."""

    def __init__(self, ids: Sequence[str], bm25: Bm25, vectors: VectorStore, embedder: Embedder) -> None:
        self._ids = list(ids)
        self._bm25 = bm25
        self._vectors = vectors
        self._embedder = embedder
        self._repair = lru_cache(maxsize=2048)(partial(repair, vocabulary=bm25.vocabulary))

    async def corrected(self, query: str) -> str:
        return self._repair(query)

    async def candidates(self, query: str, limit: int) -> list[Candidate]:
        # Both searches are CPU work, so they run in a thread and the event loop stays free.
        return await asyncio.to_thread(self._search, query, limit)

    def _search(self, query: str, limit: int) -> list[Candidate]:
        lexical = [self._ids[i] for i in self._bm25.search(query, limit)]
        dense = [self._ids[i] for i in self._vectors.search(self._embedder.query(query), limit)]
        return fuse(lexical, dense)[:limit]
