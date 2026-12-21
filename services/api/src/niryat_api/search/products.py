"""Find a product group by code, official wording or everyday name."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from tradecore.hs import digits

from niryat_api.database.models import CatalogueProduct
from niryat_api.search.sources import CandidateSource
from niryat_api.search.text import tokenize


@dataclass(frozen=True, slots=True)
class ProductHit:
    product: CatalogueProduct
    score: float


class ProductSearch:
    def __init__(self, products: Sequence[CatalogueProduct], source: CandidateSource) -> None:
        self._by_code = {product.hs6: product for product in products}
        self._codes = sorted(self._by_code)
        self._source = source
        self._name_tokens = {p.hs6: set(tokenize(f"{p.name} {p.name_hi}")) for p in products if p.is_common}

    def get(self, code: str) -> CatalogueProduct | None:
        return self._by_code.get(digits(code)[:6])

    def _by_prefix(self, code: str, limit: int) -> list[ProductHit]:
        prefix = code[:6]
        return [ProductHit(self._by_code[c], 1.0) for c in self._codes if c.startswith(prefix)][:limit]

    async def search(self, query: str, limit: int = 8) -> list[ProductHit]:
        text = query.strip()
        if re.fullmatch(r"[\d.\s]{2,14}", text) and len(digits(text)) >= 2:
            return self._by_prefix(digits(text), limit)
        wanted = set(tokenize(text))
        hits = []
        for candidate in await self._source.candidates(text, 40):
            product = self._by_code.get(candidate.id)
            if product is None:
                continue
            names = self._name_tokens.get(product.hs6, set())
            covered = len(wanted & names) / len(wanted) if wanted else 0.0
            # Curated names win over long legal descriptions that happen to share a word.
            boost = 1.0 + (0.25 if product.is_common else 0.0) + covered
            hits.append(ProductHit(product, candidate.score * boost))
        return sorted(hits, key=lambda h: -h.score)[:limit]
