"""Splits what people type or say into words that the other rules can compare."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_DIGITS = {ord(digit): str(n % 10) for n, digit in enumerate("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯")}
#: Speech recognition writes ज़ or ज, and ँ or ं, for the same word.
_SAME = {0x093C: None, 0x0901: "ं", 0x200C: None, 0x200D: None}
_TOKEN = re.compile(
    r"\d+(?:,\d+)*(?:\.\d+)?|[a-z]+(?:'[a-z]+)?|[\u0900-\u0963\u0970-\u097f]+|[\u0b80-\u0bff]+|[€₹$%/?.,;!]"
)
#: Spoken Tamil, as speech recognition writes it: இந்தியாவுல for இந்தியாவில், சைனாலருந்து for சைனாவிலிருந்து.
_SPOKEN_TAMIL = [
    (
        re.compile(r"(?:[வய][ுி])?(?:ல(?:ருந்து|ர்ந்து)|லே(?:ருந்து|ர்ந்து|ந்து))(?![\u0b80-\u0bff])|வுலிருந்து"),
        "விலிருந்து",
    ),
    (re.compile(r"வுல(?![\u0b80-\u0bff])"), "வில்"),
]
_NOT = re.compile(r"\b(do|does|did|is|are|was|wo|ca|have|has)n['’]?t\b")


@dataclass(frozen=True, slots=True)
class Token:
    text: str
    start: int
    end: int

    @property
    def is_number(self) -> bool:
        return self.text[0].isdigit()

    @property
    def is_word(self) -> bool:
        return self.text[0].isalpha() or not self.text.isascii()


def plain_digits(text: str) -> str:
    """Hindi and Tamil digits as 0 to 9. Every character keeps its position."""
    return text.translate(_DIGITS)


def normalise(text: str) -> str:
    """Lower case, digits as 0 to 9, and one spelling for letters that are often mixed up."""
    plain = unicodedata.normalize("NFC", text.lower()).translate(_DIGITS).translate(_SAME)
    for spoken, written in _SPOKEN_TAMIL:
        plain = spoken.sub(written, plain)
    return _NOT.sub(r"\1 not", plain)


def split(text: str) -> list[Token]:
    """``text`` has to be normalised. Commas and full stops are kept, because they separate thoughts."""
    return [Token(match[0], match.start(), match.end()) for match in _TOKEN.finditer(text)]
