"""Repairs typing mistakes with the words of the indexed texts: "turmric powder" becomes "turmeric powder"."""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping

from niryat_api.search.text import replace_words, tokenize


def closest(word: str, vocabulary: Iterable[str]) -> str | None:
    """The known word that ``word`` was probably meant to be. Short words and numbers are never changed."""
    if len(word) < 5 or word.isdigit():
        return None
    matches = difflib.get_close_matches(word, list(vocabulary), n=1, cutoff=0.82)
    return matches[0] if matches else None


def repair(query: str, vocabulary: Mapping[str, object]) -> str:
    unknown = [word for word in tokenize(query) if word not in vocabulary]
    return replace_words(query, {word: known for word in unknown if (known := closest(word, vocabulary))})
