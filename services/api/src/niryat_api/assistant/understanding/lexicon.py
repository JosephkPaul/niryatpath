"""Finds the words of a table in a text, whatever script they are written in and whatever ending they carry."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from niryat_api.assistant.understanding.tokens import Token, normalise
from niryat_api.search.text import find_tamil, is_tamil, stem, tamil_keys, tamil_sound


@dataclass(frozen=True, slots=True)
class Found[T]:
    """``first`` and ``last`` are the positions of the tokens, both included."""

    entry: T
    first: int
    last: int


class Lexicon[T]:
    """Maps words to entries.

    Words are separated by commas and may consist of several parts ("new york"). A word that ends in ``*`` also matches
    longer words, which is what verbs need: "தைக்க*" finds தைக்கிறோம். Words that start like one of ``never`` only sound
    similar.
    """

    def __init__(self, table: Mapping[T, str], never: tuple[str, ...] = ()) -> None:
        self._never = never
        self._exact: dict[str, T] = {}
        self._tamil: dict[str, T] = {}
        self._starts: list[tuple[str, T]] = []
        self._phrases: list[tuple[tuple[str, ...], T]] = []
        for entry, words in table.items():
            for word in filter(None, (normalise(part).strip() for part in words.split(","))):
                self._add(entry, word)
        self._starts.sort(key=lambda item: -len(item[0]))
        self._phrases.sort(key=lambda item: -len(item[0]))

    def _add(self, entry: T, word: str) -> None:
        if " " in word:
            self._phrases.append((tuple(word.split()), entry))
        elif word.endswith("*"):
            start = word[:-1]
            self._starts.append((tamil_sound(start) if is_tamil(start) else start, entry))
        elif is_tamil(word):
            self._tamil |= dict.fromkeys(tamil_keys(word), entry)
        else:
            self._exact[stem(word)] = entry

    def _one(self, token: str) -> T | None:
        if is_tamil(token):
            if (found := find_tamil(token, self._tamil)) is not None:
                return found
        elif (found := self._exact.get(stem(token))) is not None:
            return found
        heard = tamil_sound(token) if is_tamil(token) else token
        return next((entry for start, entry in self._starts if heard.startswith(start)), None)

    def _phrase(self, tokens: Sequence[Token], index: int) -> Found[T] | None:
        for words, entry in self._phrases:
            here = tokens[index : index + len(words)]
            if len(here) == len(words) and all(map(_same_word, (t.text for t in here), words)):
                return Found(entry, index, index + len(words) - 1)
        return None

    def at(self, tokens: Sequence[Token], index: int) -> Found[T] | None:
        """The entry that starts at this token. Longer matches win."""
        if not tokens[index].is_word or (self._never and tokens[index].text.startswith(self._never)):
            return None
        if found := self._phrase(tokens, index):
            return found
        entry = self._one(tokens[index].text)
        return None if entry is None else Found(entry, index, index)

    def find(self, tokens: Sequence[Token]) -> list[Found[T]]:
        found: list[Found[T]] = []
        for index in range(len(tokens)):
            if (not found or index > found[-1].last) and (match := self.at(tokens, index)):
                found.append(match)
        return found


def _same_word(token: str, word: str) -> bool:
    if token == word:
        return True
    if is_tamil(word):
        return is_tamil(token) and find_tamil(token, dict.fromkeys(tamil_keys(word), True)) is not None
    return stem(token) == stem(word)
