"""One message, prepared once, so that every rule looks at the same words."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property

from niryat_api.assistant.understanding.lexicon import Found, Lexicon
from niryat_api.assistant.understanding.numbers import Number, find_numbers
from niryat_api.assistant.understanding.places import COUNTRIES
from niryat_api.assistant.understanding.tokens import Token, normalise, split
from niryat_api.assistant.understanding.work import STEPS
from niryat_api.search.text import T_SHIRT

#: Words that say "this is about me", or that limit a statement: people describe their own work with them.
SELF: Lexicon[str] = Lexicon(
    {
        "self": "i, we, our, my, us, myself, ourselves, mine, main, mai, hum, ham, hamare, hamara, mera, mere, khud, apna, apne,"
        " मैं, मै, हम, हमारे, हमारा, हमारी, मेरा, मेरे, मेरी, खुद, अपना, अपने, अपनी, हूं, हूँ, நான், நாங்கள், நாங்க, எங்கள், எங்க,"
        " என், என்னுடைய, சொந்த, நாமே, நாங்களே, நானே",
        "only": "only, just, sirf, keval, bas, सिर्फ, केवल, बस, மட்டும், மட்டுமே",
    }
)
_NEGATION: Lexicon[str] = Lexicon(
    {
        "before": "not, no, never, without, dont, बिना, bina",
        "after": "नहीं, नही, nahi, nahin, nhi, इल्ले, இல்லை, இல்ல, கிடையாது, மாட்டோம், மாட்டேன், இல்லாமல்",
    }
)
#: Endings of Tamil verbs: "we do", "I do".
_TAMIL_FIRST_PERSON = ("றோம்", "றேன்", "றோங்க", "ோம்", "ேன்")
_TAMIL_NEGATIVE = ("ில்லை", "ில்ல")


@dataclass(frozen=True)
class Message:
    original: str
    text: str = field(init=False)
    tokens: list[Token] = field(init=False)

    def __post_init__(self) -> None:
        text = normalise(T_SHIRT.sub("t ", self.original))
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "tokens", split(text))

    def word(self, index: int) -> str:
        """The word at a position, or nothing beyond the ends."""
        return self.tokens[index].text if 0 <= index < len(self.tokens) else ""

    def words(self, first: int, last: int) -> list[str]:
        return [token.text for token in self.tokens[max(first, 0) : last + 1]]

    def has(self, words: Iterable[str]) -> bool:
        return not self.vocabulary.isdisjoint(words)

    @cached_property
    def vocabulary(self) -> frozenset[str]:
        return frozenset(token.text for token in self.tokens)

    @cached_property
    def length(self) -> int:
        return sum(token.is_word or token.is_number for token in self.tokens)

    @cached_property
    def numbers(self) -> list[Number]:
        return list(find_numbers(self.tokens))

    @cached_property
    def countries(self) -> list[Found[str]]:
        return COUNTRIES.find(self.tokens)

    @cached_property
    def steps(self) -> list[Found[str]]:
        """Every word for a production step, also those that the speaker denies."""
        return STEPS.find(self.tokens)

    @cached_property
    def is_question(self) -> bool:
        asks = {
            "what",
            "which",
            "how",
            "when",
            "why",
            "can",
            "does",
            "is",
            "are",
            "do",
            "will",
            "should",
            "must",
        }
        return "?" in self.vocabulary or self.word(0) in asks

    @cached_property
    def is_about_the_speaker(self) -> bool:
        return bool(SELF.find(self.tokens)) or any(
            token.text.endswith(_TAMIL_FIRST_PERSON) for token in self.tokens
        )

    @cached_property
    def denied(self) -> frozenset[int]:
        """Positions of the words that a "not" belongs to: the next ones in English, the last ones in Hindi and Tamil."""
        positions: set[int] = set()
        for index, token in enumerate(self.tokens):
            found = _NEGATION.at(self.tokens, index)
            where = found.entry if found else "after" if token.text.endswith(_TAMIL_NEGATIVE) else ""
            if where == "before":
                positions |= self._until_break(range(index + 1, index + 6))
            elif where == "after":
                positions |= self._until_break(range(index, index - 5, -1))
        return frozenset(positions)

    def _until_break(self, positions: Iterable[int]) -> set[int]:
        """A comma, a full stop, "but" or "only" ends what a "not" covers."""
        ends = {
            ",",
            ".",
            ";",
            "?",
            "!",
            "but",
            "only",
            "just",
            "लेकिन",
            "सिर्फ",
            "lekin",
            "sirf",
            "ஆனால்",
            "மட்டும்",
            "",
        }
        covered: set[int] = set()
        for position in positions:
            if self.word(position) in ends:
                break
            covered.add(position)
        return covered
