"""Search in our notes about the agreement and EU rules, and in the official texts behind them."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from tradecore.hs import digits, matches_any

from niryat_api.database.models import KnowledgePassage
from niryat_api.search.library import LawHit, LibrarySearch
from niryat_api.search.rerank import Reranker
from niryat_api.search.sources import CandidateSource


@dataclass(frozen=True, slots=True)
class PassageHit:
    passage: KnowledgePassage
    score: float
    #: How well the note answers the first query, from the re-ranker. None without a re-ranker.
    relevance: float | None = None


@dataclass(frozen=True, slots=True)
class Found:
    """What one search returns. The relevance of notes and laws comes from the same model, so it can be compared."""

    notes: list[PassageHit]
    laws: list[LawHit] = field(default_factory=list)


def _product_fit(passage: KnowledgePassage, code: str) -> float:
    """Prefer notes about the user's product, and push down notes about other sectors."""
    if "*" in passage.hs:
        return 1.0
    return 1.4 if matches_any(code, passage.hs) else 0.5


_ARTICLES = re.compile(
    r"(?:\b(?:articles?|art\.)|अनुच्छेद|பிரிவு)\s*(\d+(?:\.\d+)?(?:(?:,| and| to|, and)\s+\d+\.\d+)*)",
    re.IGNORECASE,
)


def articles_in(text: str) -> set[str]:
    """The numbers in "Article 3.4" or "Articles 3.9 and 3.10"."""
    return {number for group in _ARTICLES.findall(text) for number in re.findall(r"\d+(?:\.\d+)?", group)}


class KnowledgeSearch:
    def __init__(
        self,
        passages: Mapping[str, KnowledgePassage],
        source: CandidateSource,
        reranker: Reranker | None = None,
        library: LibrarySearch | None = None,
    ) -> None:
        self._passages = passages
        self.source = source
        self._reranker = reranker
        #: None without the shared folder, or if its documents are not indexed.
        self.library = library

    def get(self, passage_id: str) -> KnowledgePassage | None:
        return self._passages.get(passage_id)

    def _citing(self, articles: set[str]) -> set[str]:
        """Whoever names an article wants that one. Models of meaning see hardly any difference between 3.4 and 3.5."""
        if not articles:
            return set()
        notes = self._passages.items()
        about = {
            id_
            for id_, note in notes
            if any(articles == articles_in(source["label"]) for source in note.sources)
        }
        return about or {id_ for id_, note in notes if articles & articles_in(note.text)}

    async def find(
        self, queries: Sequence[str], *, code: str = "", topic: str = "", limit: int = 5, laws: int = 3
    ) -> Found:
        """The notes that answer a question, and the places in the official texts."""
        notes = await self.search(queries, code=code, topic=topic, limit=limit)
        if self.library is None or not queries or not laws:
            return Found(notes)
        best = notes[0] if notes else None
        found = await self.library.search(
            queries[0],
            code=code,
            note=best.passage if best else None,
            note_relevance=best.relevance if best else None,
            wants_services=topic == "services",
            limit=laws,
        )
        return Found(notes, found)

    async def search(
        self, queries: Sequence[str], *, code: str = "", topic: str = "", limit: int = 6
    ) -> list[PassageHit]:
        """Search with one or more phrasings of the same question and merge the results.

        With a ``topic``, every note about it is compared with the question, and no other note.
        """
        best: dict[str, float] = {id_: 0.0 for id_, note in self._passages.items() if topic in note.topics}
        product = digits(code)
        queries = [await self.source.corrected(query) for query in queries]
        for query in queries:
            for candidate in await self.source.candidates(query, 24):
                passage = self._passages.get(candidate.id)
                if passage is None:
                    continue
                score = candidate.score * (_product_fit(passage, product) if product else 1.0)
                best[candidate.id] = max(best.get(candidate.id, 0.0), score)
        if topic:
            best = {id_: score for id_, score in best.items() if topic in self._passages[id_].topics}
        cited = self._citing(articles_in(queries[0])) if queries else set()
        best |= {id_: best.get(id_, 0.0) for id_ in cited}
        ranked = sorted(best, key=lambda id_: (id_ not in cited, -best[id_]))
        relevance: dict[str, float] = {}
        if self._reranker and queries:
            ranked, relevance = await self._rerank(self._reranker, queries[0], ranked[: 24 if topic else 16])
            ranked.sort(key=lambda id_: id_ not in cited)
        return [PassageHit(self._passages[id_], best[id_], relevance.get(id_)) for id_ in ranked[:limit]]

    async def _rerank(
        self, reranker: Reranker, query: str, ids: list[str]
    ) -> tuple[list[str], dict[str, float]]:
        """Two opinions are better than one: the final order averages both rankings."""
        texts = [f"{self._passages[i].heading} {self._passages[i].text}" for i in ids]
        relevance = dict(zip(ids, await reranker.scores(query, texts), strict=True))
        model_rank = {id_: rank for rank, id_ in enumerate(sorted(ids, key=lambda id_: -relevance[id_]))}
        order = {id_: rank + 2 * model_rank[id_] for rank, id_ in enumerate(ids)}
        return sorted(ids, key=lambda id_: order[id_]), relevance
