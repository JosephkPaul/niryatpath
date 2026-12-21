"""Search in the curated notes about the agreement and EU rules."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from tradecore.hs import digits, matches_any

from niryat_api.database.models import KnowledgePassage
from niryat_api.search.rerank import Reranker
from niryat_api.search.sources import CandidateSource


@dataclass(frozen=True, slots=True)
class PassageHit:
    passage: KnowledgePassage
    score: float


def _product_fit(passage: KnowledgePassage, code: str) -> float:
    """Prefer notes about the user's product, and push down notes about other sectors."""
    if "*" in passage.hs:
        return 1.0
    return 1.4 if matches_any(code, passage.hs) else 0.5


class KnowledgeSearch:
    def __init__(
        self,
        passages: Mapping[str, KnowledgePassage],
        source: CandidateSource,
        reranker: Reranker | None = None,
    ) -> None:
        self._passages = passages
        self._source = source
        self._reranker = reranker

    def get(self, passage_id: str) -> KnowledgePassage | None:
        return self._passages.get(passage_id)

    async def search(self, queries: Sequence[str], *, code: str = "", limit: int = 6) -> list[PassageHit]:
        """Search with one or more phrasings of the same question and merge the results."""
        best: dict[str, float] = {}
        product = digits(code)
        for query in queries:
            for candidate in await self._source.candidates(query, 24):
                passage = self._passages.get(candidate.id)
                if passage is None:
                    continue
                score = candidate.score * (_product_fit(passage, product) if product else 1.0)
                best[candidate.id] = max(best.get(candidate.id, 0.0), score)
        ranked = sorted(best, key=lambda id_: -best[id_])
        if self._reranker and queries:
            ranked = await self._rerank(self._reranker, queries[0], ranked[:16])
        return [PassageHit(self._passages[id_], best[id_]) for id_ in ranked[:limit]]

    async def _rerank(self, reranker: Reranker, query: str, ids: list[str]) -> list[str]:
        """Two opinions are better than one: the final order averages both rankings."""
        texts = [f"{self._passages[i].heading} {self._passages[i].text}" for i in ids]
        logits = await reranker.scores(query, texts)
        by_model = sorted(range(len(ids)), key=lambda i: -logits[i])
        model_rank = {ids[i]: rank for rank, i in enumerate(by_model)}
        return sorted(ids, key=lambda id_: ids.index(id_) + 2 * model_rank[id_])
