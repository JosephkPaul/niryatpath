"""Find a product group by code, official wording or everyday name."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from tradecore.hs import digits

from niryat_api.database.models import CatalogueProduct
from niryat_api.search.sources import CandidateSource
from niryat_api.search.text import tokenize

#: Words of trade questions that also occur in product names or keywords.
NOT_A_PRODUCT = frozenset(
    "duty tariff rate export import eu europe india indian agreement deal market product good"
    " origin rule certificate label chinese china foreign material raw yarn fabric paper form"
    " book service trade company business other article part free start date record keep need"
    " want sell price cost value document statement number work new small large".split()
) | set(tokenize("कपड़ा चीन माल उत्पाद"))


#: A word that fits at most 8 of our 244 everyday products scores 3.4.
SPECIFIC_ENOUGH = 3.3


@dataclass(frozen=True, slots=True)
class ProductHit:
    product: CatalogueProduct
    score: float


class ProductSearch:
    def __init__(self, products: Sequence[CatalogueProduct], source: CandidateSource) -> None:
        self._by_code = {product.hs6: product for product in products}
        self._codes = sorted(self._by_code)
        self._source = source
        common = [p for p in products if p.is_common]
        self._name_tokens = {p.hs6: set(tokenize(f"{p.name} {p.name_hi}")) for p in common}
        self._everyday = {p.hs6: self._name_tokens[p.hs6] | set(tokenize(p.keywords)) for p in common}
        counts = Counter(word for words in self._everyday.values() for word in words)
        self._rarity = {word: math.log(len(common) / count) for word, count in counts.items()}

    def get(self, code: str) -> CatalogueProduct | None:
        return self._by_code.get(digits(code)[:6])

    def mentioned_in(self, question: str) -> CatalogueProduct | None:
        """The product a question talks about, judged only by everyday product names.

        Rare words count more, and a single word that fits many products ("steel") is not enough.
        """
        words = set(tokenize(question)) - NOT_A_PRODUCT
        best, best_score = None, 0.0
        for hs6, everyday in self._everyday.items():
            score = sum(self._rarity[word] for word in words & everyday)
            score += 0.3 * len(words & self._name_tokens[hs6])
            if score > best_score:
                best, best_score = hs6, score
        return self._by_code[best] if best and best_score >= SPECIFIC_ENOUGH else None

    def _by_prefix(self, code: str, limit: int) -> list[ProductHit]:
        prefix = code[:6]
        return [ProductHit(self._by_code[c], 1.0) for c in self._codes if c.startswith(prefix)][:limit]

    async def search(self, query: str, limit: int = 8) -> list[ProductHit]:
        text = query.strip()
        if re.fullmatch(r"[\d.\s]{2,14}", text) and len(digits(text)) >= 2:
            return self._by_prefix(digits(text), limit)
        text = await self._source.corrected(text)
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
