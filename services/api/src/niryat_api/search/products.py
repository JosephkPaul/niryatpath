"""Find a product group by code, official wording or everyday name."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from tradecore.hs import digits
from tradecore.reference import TRADE, data_dir, read_csv

from niryat_api.database.models import CatalogueProduct
from niryat_api.search.sources import CandidateSource
from niryat_api.search.text import english_keywords, tokenize

#: Words of trade questions that also occur in product names or keywords.
NOT_A_PRODUCT = frozenset(
    "duty tariff rate export import eu europe india indian agreement deal market product good"
    " origin rule certificate label chinese china foreign material raw yarn fabric paper form"
    " book service trade company business other article part free start date record keep need"
    " want sell price cost value document statement number work new small large make made hand handmade item thing".split()
) | set(tokenize("कपड़ा चीन माल उत्पाद"))


#: A word that fits at most 8 of our 244 everyday products scores 3.4.
SPECIFIC_ENOUGH = 3.3
#: Products whose score is this close to the best one fit about as well.
ABOUT_AS_GOOD = 0.5
MAX_MENTIONED = 4

#: Names that people use, and the words of our own names for the same thing.
_ALSO_CALLED = {
    re.compile(pattern): words
    for pattern, words in {
        r"\b(car|auto|automobile|vehicle|spare|motor)[ -]?(spare |ke |के )?(part|component)s?\b": "vehicle auto components",
        r"\b(stainless )?steel (water )?(bottle|flask|tumbler)s?\b": "stainless steel kitchenware",
        r"\btablets? (medicine|strip)s?\b": "medicine",
    }.items()
}


@cache
def _sold_to_eu() -> dict[str, float]:
    """What India sold to the EU in the last year of our data, in euro for each product group."""
    rows = [row for row in read_csv(data_dir() / "reference" / TRADE) if row["partner"] == "IN"]
    last = max(row["year"] for row in rows)
    return {row["hs6"]: float(row["value_eur"]) for row in rows if row["year"] == last}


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

    def mentioned(self, words: str) -> list[ProductHit]:
        """The everyday products that these words may mean, best first. "T-shirts" is one, "bags" are several.

        Rare words count more, and a single word that fits many products ("steel") is not enough. Of products that fit
        equally well, those come first that India sells most to the EU, because one of them is probably meant.
        """
        text = english_keywords(words).lower()
        also = " ".join(names for pattern, names in _ALSO_CALLED.items() if pattern.search(text))
        wanted = set(tokenize(f"{words} {also}")) - NOT_A_PRODUCT
        scores = {
            hs6: sum(self._rarity[word] for word in wanted & everyday)
            + 0.3 * len(wanted & self._name_tokens[hs6])
            for hs6, everyday in self._everyday.items()
        }
        best = max(scores.values(), default=0.0)
        if best < SPECIFIC_ENOUGH:
            return []
        close = [hs6 for hs6, score in scores.items() if score >= best - ABOUT_AS_GOOD]
        # Rice cakes list "rice" as an ingredient. A product that has the word in its name is meant more often.
        close = [hs6 for hs6 in close if self._is_named(hs6, wanted)] or close
        sold = _sold_to_eu() if len(close) > 1 else {}
        close.sort(key=lambda hs6: (-round(scores[hs6], 1), -sold.get(hs6, 0.0), hs6))
        return [ProductHit(self._by_code[hs6], scores[hs6]) for hs6 in close[:MAX_MENTIONED]]

    def _is_named(self, hs6: str, wanted: set[str]) -> bool:
        """Also through a compound: a handbag is a bag."""
        return any(name.endswith(word) for name in self._name_tokens[hs6] for word in wanted if len(word) > 2)

    def mentioned_in(self, question: str) -> CatalogueProduct | None:
        """The product that a question most probably talks about, judged only by everyday product names."""
        hits = self.mentioned(question)
        return hits[0].product if hits else None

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
