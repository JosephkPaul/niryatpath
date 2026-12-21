"""Repairs typing mistakes with the words of the indexed texts: "turmric powder" becomes "turmeric powder"."""

from __future__ import annotations

import difflib
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence

from niryat_api.search.text import replace_words, tokenize

#: Shared groups of three letters that make a word worth a closer look. "shirmp" and "shrimp" have 0.27.
SIMILARITY = 0.2
CANDIDATES = 20


def closest(word: str, similar: Sequence[str]) -> str | None:
    """The known word that ``word`` was probably meant to be. Short words and numbers are never changed."""
    if len(word) < 5 or word.isdigit():
        return None
    matches = difflib.get_close_matches(word, similar, n=1, cutoff=0.82)
    return matches[0] if matches else None


def _trigrams(word: str) -> frozenset[str]:
    padded = f"  {word} "
    return frozenset(padded[i : i + 3] for i in range(len(padded) - 2))


class Vocabulary:
    """Finds similar words through their groups of three letters, like the extension pg_trgm of PostgreSQL."""

    def __init__(self, words: Iterable[str]) -> None:
        self._trigrams = {word: _trigrams(word) for word in words}
        self._words: dict[str, list[str]] = defaultdict(list)
        for word, groups in self._trigrams.items():
            for group in groups:
                self._words[group].append(word)

    def similar(self, word: str) -> list[str]:
        """Best first. Looks only at words that share a group, so it stays fast with a large vocabulary."""
        own = _trigrams(word)
        shared = Counter(other for group in own for other in self._words.get(group, ()))
        scores = {
            other: count / (len(own) + len(self._trigrams[other]) - count) for other, count in shared.items()
        }
        found = [other for other, score in scores.items() if score >= SIMILARITY]
        return sorted(found, key=lambda other: (-scores[other], other))[:CANDIDATES]

    def repair(self, query: str) -> str:
        unknown = {word for word in tokenize(query) if word not in self._trigrams}
        repaired = {word: closest(word, self.similar(word)) for word in unknown}
        return replace_words(query, {word: known for word, known in repaired.items() if known})
