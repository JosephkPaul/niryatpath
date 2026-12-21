"""BM25 over an in-memory inverted index."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

from niryat_api.search.text import tokenize


class Bm25:
    """Okapi BM25. For a few thousand short documents a plain dictionary beats a search server."""

    def __init__(self, documents: Sequence[str], *, k1: float = 1.2, b: float = 0.75) -> None:
        lengths = np.zeros(len(documents))
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for number, document in enumerate(documents):
            counts = Counter(tokenize(document))
            lengths[number] = sum(counts.values())
            for term, count in counts.items():
                postings[term].append((number, count))
        average = lengths.mean() if len(documents) else 1.0
        norm = k1 * (1 - b + b * lengths / max(average, 1.0))
        self._size = len(documents)
        self._weights: dict[str, tuple[NDArray[np.int64], NDArray[np.float64]]] = {}
        for term, entries in postings.items():
            ids = np.array([e[0] for e in entries])
            counts_in_doc = np.array([e[1] for e in entries], dtype=float)
            idf = np.log(1 + (self._size - len(ids) + 0.5) / (len(ids) + 0.5))
            self._weights[term] = (ids, idf * counts_in_doc * (k1 + 1) / (counts_in_doc + norm[ids]))

    @property
    def vocabulary(self) -> Mapping[str, object]:
        return self._weights

    def search(self, query: str, limit: int) -> list[int]:
        """Document numbers, best first."""
        scores = np.zeros(self._size)
        for term in tokenize(query):
            if term in self._weights:
                ids, weights = self._weights[term]
                scores[ids] += weights
        order = np.argsort(-scores, kind="stable")[:limit]
        return [int(i) for i in order if scores[i] > 0]
