"""Places in a law that somebody names: "Article 3.18", "REACH Annex XVII, entry 43", "Regulation 2023/1115".

Both sides need this. A question that names an article wants exactly that one, and neither words nor meaning tell
Article 3.4 from Article 3.5. And every note names the articles that it was written from, so a note that fits the
question also leads to the right place in the law, even if the two share hardly any words.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from tradecore.library import Document

#: "3.18", "9", "2a", "14-A.4". Only the agreement has numbers with a dot or a hyphen.
_ARTICLE = r"\d+(?:-[A-Z]\b)?(?:\.\d+)?[a-z]{0,2}\b"
#: "XVII", "3-B", "3-B-4". People also write "3B".
_ANNEX = r"(?:[IVXL]+[a-z]?|\d+\s?-?\s?[A-Z](?:-\d+)?)\b"
_AND = r"(?:\s*,\s*(?:and\s+)?|\s+(?:and|or)\s+)"
_TO = r"(?:\s+to\s+|\s*[-–]\s*)"


def _several(number: str) -> str:
    """One number, or a list such as "3.16, 3.17 and 3.22", or a range such as "3.6 to 3.13"."""
    return rf"({number}(?:(?:{_AND}|{_TO}){number})*)"


_ARTICLES = re.compile(rf"(?:\bart(?:icles?|\.)?|अनुच्छेद|பிரிவு)\s*{_several(_ARTICLE)}", re.IGNORECASE)
_ANNEXES = re.compile(rf"\b(annex(?:es|ures?)?|appendix|appendices)\s+{_several(_ANNEX)}", re.IGNORECASE)
_PARAGRAPHS = re.compile(rf"\bpara(?:graphs?|s|\.)?\s*{_several(r'\d+\.\d+')}", re.IGNORECASE)
_DETAILS = re.compile(rf"\b(entr(?:y|ies)|notes?)\s+{_several(r'\d+')}", re.IGNORECASE)
_LAW_NUMBER = re.compile(r"\b(\d{2,4})/(\d{2,4})\b")

#: Names that people use for a law. An abbreviation counts in capital letters only: "reach" is also a verb.
_NAMES = {
    r"REACH|(?i:reach (?=registration|regulation|rules?|law|annex))": ["eu-reach"],
    r"CBAM|(?i:carbon border (?:tax|charge|adjustment))": ["eu-cbam", "guidance-cbam"],
    r"EUDR|(?i:deforestation (?:law|rules?|regulation))": ["eu-deforestation", "guidance-deforestation"],
    r"GSP": ["eu-gsp", "eu-gsp-suspension", "guidance-gsp"],
    r"GPSR|(?i:product safety (?:law|rules?|regulation))": ["eu-product-safety"],
    r"PPWR|(?i:packaging (?:law|rules?|regulation))": ["eu-packaging"],
    r"(?i:\brohs)": ["eu-rohs"],
    r"EMC": ["eu-emc"],
    r"(?i:low[ -]voltage)": ["eu-low-voltage"],
    r"(?i:machinery (?:law|rules?|regulation|directive))": ["eu-machinery"],
    r"(?i:toy safety|toys? (?:law|rules?|regulation|directive))": ["eu-toys", "eu-toys-2009"],
    r"(?i:cosmetics? (?:law|rules?|regulation))": ["eu-cosmetics"],
    r"(?i:textile (?:label\w* )?(?:law|rules?|regulation))": ["eu-textile-labels"],
    r"(?i:footwear (?:label\w* )?(?:law|rules?|directive))": ["eu-footwear-labels"],
    r"(?i:batter(?:y|ies) (?:law|rules?|regulation))": ["eu-batteries"],
    r"(?i:forced labour (?:law|rules?|regulation|ban))": ["eu-forced-labour"],
    r"(?i:organic (?:law|rules?|regulation))": ["eu-organic"],
    r"(?i:plant health (?:law|rules?|regulation))": ["eu-plant-health"],
    r"(?i:handbook of procedures|DGFT)": ["india-export-procedures"],
}
_BY_NAME = [(re.compile(rf"\b(?:{pattern})"), documents) for pattern, documents in _NAMES.items()]


@dataclass(frozen=True, slots=True)
class Cited:
    """What a text names. Both parts can be empty."""

    #: In the words of our passages, in small letters: "article 3.18", "annex xvii, entry 43".
    places: tuple[str, ...] = ()
    #: Ids of documents.
    laws: frozenset[str] = frozenset()
    #: Whoever gives the number of a law or an article wants to read the law, not only something about it.
    is_exact: bool = False


def _numbers(text: str) -> list[str]:
    """ "3.6 to 3.8 and 3.11" gives 3.6, 3.7, 3.8 and 3.11."""
    numbers: list[str] = []
    for part in re.split(_AND, text):
        first, *rest = re.split(_TO, part) if re.search(r"\s", part) or "–" in part else [part]
        numbers.append(first)
        if rest:
            stem, start = re.fullmatch(r"(.*?)(\d*)", first).groups()  # type: ignore[union-attr]
            end = rest[-1].removeprefix(stem)
            if start and end.isdigit():
                numbers += [f"{stem}{n}" for n in range(int(start) + 1, min(int(end), int(start) + 30) + 1)]
    return numbers


def _annex_name(number: str) -> str:
    """ "3B" and "3 b" are "3-b"."""
    return re.sub(r"^(\d+)\s?-?\s?([a-z])", r"\1-\2", number.lower())


class CitationReader:
    """Knows the laws of the library by number and by name."""

    def __init__(self, documents: Iterable[Document]) -> None:
        self._by_number: dict[frozenset[int], set[str]] = {}
        self._by_address: dict[str, str] = {}
        for document in documents:
            self._by_address[document.url.partition("#")[0]] = document.id
            for numbers in _LAW_NUMBER.findall(document.short_title):
                self._by_number.setdefault(_key(*numbers), set()).add(document.id)

    def read(self, text: str, address: str = "") -> Cited:
        """``address``: the link that belongs to the text, if there is one. It may tell which document is meant."""
        places = self._places(text)
        numbered = {
            law for found in _LAW_NUMBER.findall(text) for law in self._by_number.get(_key(*found), ())
        }
        named = {law for pattern, laws in _BY_NAME if pattern.search(text) for law in laws}
        linked = {self._by_address[address]} if address in self._by_address else set()
        return Cited(tuple(places), frozenset(numbered or named or linked), bool(places or numbered))

    def _places(self, text: str) -> list[str]:
        places = [
            f"article {number.lower()}" for group in _ARTICLES.findall(text) for number in _numbers(group)
        ]
        places += [f"paragraph {number}" for group in _PARAGRAPHS.findall(text) for number in _numbers(group)]
        details = [
            f"{'entry' if kind.lower().startswith('entr') else 'note'} {number}"
            for kind, group in _DETAILS.findall(text)
            for number in _numbers(group)
        ]
        for kind, group in _ANNEXES.findall(text):
            name = "appendix" if kind.lower().startswith("app") else "annex"
            for number in _numbers(group):
                annex = f"{name} {_annex_name(number)}"
                places += [f"{annex}, {detail}" for detail in details] or [annex]
        return list(dict.fromkeys(places))


def _key(first: str, second: str) -> frozenset[int]:
    """ "2023/1115" and "1115/2023", "94/11" and "1994/11": the same law, whatever the order and the century."""
    numbers = [int(first), int(second)]
    short = [number for number in numbers if number < 100]
    if short and not any(number // 100 in (19, 20) for number in numbers):
        numbers[numbers.index(max(short))] += 1900
    return frozenset(numbers)
