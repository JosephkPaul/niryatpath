"""Numbers in digits and in words: "1,00,000", "2.5 lakh", "पचास हज़ार", "இரண்டயிரத்தி பதினேழில்"."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache

from niryat_api.assistant.understanding.tokens import Token, normalise
from niryat_api.search.text import is_tamil, tamil_sound


@dataclass(frozen=True, slots=True)
class Number:
    """A number and the tokens it was made from (``last`` is included)."""

    value: float
    first: int
    last: int


@dataclass(frozen=True, slots=True)
class _Part:
    """``plus`` is added to the number so far, ``times`` multiplies it, ``shift`` changes the next number."""

    plus: float = 0
    times: int = 0
    shift: float = 0


_ENGLISH = {
    word: value
    for value, words in {
        **dict(
            enumerate(
                "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"
                " sixteen seventeen eighteen nineteen".split()
            )
        ),
        20: "twenty",
        30: "thirty",
        40: "forty fourty",
        50: "fifty",
        60: "sixty",
        70: "seventy",
        80: "eighty",
        90: "ninety",
    }.items()
    for word in words.split()
}
_ENGLISH_SCALES = {
    "hundred": 100,
    "thousand": 1000,
    "thousands": 1000,
    "k": 1000,
    "million": 1_000_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
}

#: From 1 to 99. Hindi has an own word for each of them, and some have two spellings.
_HINDI = (
    "एक|दो|तीन|चार|पाँच पांच|छह छः छे छ|सात|आठ|नौ|दस|ग्यारह|बारह|तेरह|चौदह|पंद्रह पन्द्रह|सोलह|सत्रह|अठारह|उन्नीस|बीस"
    "|इक्कीस|बाईस|तेईस|चौबीस|पच्चीस|छब्बीस|सत्ताईस|अट्ठाईस अठाईस|उनतीस|तीस|इकतीस|बत्तीस|तैंतीस|चौंतीस|पैंतीस|छत्तीस|सैंतीस"
    "|अड़तीस|उनतालीस|चालीस|इकतालीस|बयालीस|तैंतालीस|चौवालीस|पैंतालीस|छियालीस|सैंतालीस|अड़तालीस|उनचास|पचास|इक्यावन|बावन"
    "|तिरपन|चौवन|पचपन|छप्पन|सत्तावन|अट्ठावन|उनसठ|साठ|इकसठ|बासठ|तिरसठ|चौंसठ|पैंसठ|छियासठ|सड़सठ|अड़सठ|उनहत्तर|सत्तर"
    "|इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|पचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उनासी|अस्सी|इक्यासी|बयासी|तिरासी|चौरासी|पचासी|छियासी"
    "|सत्तासी|अट्ठासी|नवासी|नब्बे|इक्यानवे|बानवे|तिरानवे|चौरानवे|पंचानवे|छियानवे|सत्तानवे|अट्ठानवे|निन्यानवे"
)
_HINDI_SCALES = {
    "सौ": 100,
    "हज़ार हज़ारों": 1000,
    "लाख लाखों": 100_000,
    "करोड़ करोड़ों": 10_000_000,
    "मिलियन": 1_000_000,
}
_HINDI_SHIFTS = {"साढ़े": 0.5, "सवा": 0.25, "पौने": -0.25}

#: Hindi in Latin letters. The small numbers only count in front of a Hindi scale, because "do" and "the" are English.
_LATIN_HINDI = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15, "bees": 20, "bis": 20, "pachees": 25,
    "pachchis": 25, "tees": 30, "tis": 30, "paintees": 35, "chalis": 40, "chaalis": 40, "paintalis": 45,
    "pachas": 50, "pachaas": 50, "saath": 60, "sath": 60, "sattar": 70, "pachattar": 75, "assi": 80, "nabbe": 90,
}  # fmt: skip
_LATIN_HINDI_SCALES = {
    "sau": 100,
    "hazar": 1000,
    "hazaar": 1000,
    "hajar": 1000,
    "hajaar": 1000,
    "karod": 10_000_000,
    "karor": 10_000_000,
}
_LATIN_HINDI_SHIFTS = {"sadhe": 0.5, "saadhe": 0.5, "sava": 0.25, "savaa": 0.25, "paune": -0.25}

_TAMIL_UNITS = "ஒன்று ஒரு ஒண்ணு|இரண்டு ரெண்டு இரு|மூன்று மூணு|நான்கு நாலு|ஐந்து அஞ்சு|ஆறு|ஏழு|எட்டு|ஒன்பது ஒம்பது"
_TAMIL_TEENS = (
    "பத்து|பதினொன்று பதினொன்னு|பன்னிரண்டு பன்னெண்டு|பதிமூன்று பதிமூணு|பதினான்கு பதினாலு|பதினைந்து பதினஞ்சு|பதினாறு|பதினேழு|பதினெட்டு"
    "|பத்தொன்பது பத்தொம்பது"
)
#: The word for 20 to 90, and its form in front of a unit: இருபது, இருபத்தி ஐந்து, இருபத்தைந்து.
_TAMIL_TENS = {
    20: "இருபது இருபத்",
    30: "முப்பது முப்பத்",
    40: "நாற்பது நாற்பத்",
    50: "ஐம்பது ஐம்பத்",
    60: "அறுபது அறுபத்",
    70: "எழுபது எழுபத்",
    80: "எண்பது எண்பத்",
    90: "தொண்ணூறு தொண்ணூற்",
}
_TAMIL_HUNDREDS = (
    "நூறு நூற்று|இருநூறு இருநூற்று|முந்நூறு முன்னூறு முந்நூற்று முன்னூற்று|நானூறு நானூற்று|ஐந்நூறு ஐநூறு ஐந்நூற்று ஐநூற்று"
    "|அறுநூறு அறுநூற்று|எழுநூறு எழுநூற்று|எண்ணூறு எண்ணூற்று|தொள்ளாயிரம் தொள்ளாயிரத்து"
)
_TAMIL_SCALES = {
    1000: "ஆயிரம் ஆயிரத்து",
    100_000: "லட்சம் லட்சத்து இலட்சம் லச்சம் லட்ச",
    10_000_000: "கோடி கோடியே",
}


def _key(word: str) -> str:
    """The sound of a Tamil number without its last vowel or -m, which change in front of the next number."""
    return re.sub(r"(?:il|[uimae])$", "", tamil_sound(word))


@cache
def _tamil_numbers() -> Mapping[str, _Part]:
    """Every number that is written as one word, also the glued ones such as முப்பத்தைந்தாயிரம் (35,000)."""
    units = {n: group.split() for n, group in enumerate(_TAMIL_UNITS.split("|"), 1)}
    below_100 = {**units, **{n: g.split() for n, g in enumerate(_TAMIL_TEENS.split("|"), 10)}}
    for ten, forms in _TAMIL_TENS.items():
        below_100[ten] = [*forms.split(), forms.split()[1] + "து"]
        for unit, words in units.items():
            below_100[ten + unit] = [forms.split()[1] + "\u200c" + word for word in words]
    table: dict[str, _Part] = {}
    for number, words in below_100.items():
        for word in words:
            sound = _joined(word)
            # A glued word loses the vowel between its parts, so 50 and 1,000 become ஐம்பதாயிரம்.
            table.setdefault(f"{_stripped(sound)}yir", _Part(plus=number * 1000))
            table.setdefault(f"{_stripped(sound)}yirt", _Part(plus=number * 1000))
            table.setdefault(_stripped(sound), _Part(plus=number))
            if "\u200c" not in word:  # இரண்டரை is two and a half
                table.setdefault(f"{_stripped(sound)}r", _Part(plus=number + 0.5))
    for hundreds, group in enumerate(_TAMIL_HUNDREDS.split("|"), 1):
        table |= {_key(word): _Part(plus=hundreds * 100) for word in group.split()}
    for scale, words_of_scale in _TAMIL_SCALES.items():
        table |= {_key(word): _Part(times=scale) for word in words_of_scale.split()}
    return table


def _stripped(sound: str) -> str:
    return re.sub(r"[uimae]$", "", sound)


def _joined(word: str) -> str:
    """The sound of a word whose parts are marked with a joiner: the first vowel of the second part melts away."""
    first, _, second = word.partition("\u200c")
    if not second:
        return tamil_sound(first)
    unit = tamil_sound(second)
    melted = unit.removeprefix("a").replace("E", "e")
    return tamil_sound(first) + melted


def _differ_by_one(a: str, b: str) -> bool:
    """One letter more, less or different."""
    if abs(len(a) - len(b)) > 1:
        return False
    start = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return a[start + 1 :] == b[start + 1 :] or a[start:] == b[start + 1 :] or a[start + 1 :] == b[start:]


@cache
def _tamil(word: str) -> _Part | None:
    if word == "அரை":  # sounds like ஆறு (six)
        return _Part(plus=0.5)
    table = _tamil_numbers()
    key = _key(word)
    if key in table:
        return table[key]
    if (bare := _key(key)) in table:  # a case ending: பதினேழில்
        return table[bare]
    if len(key) < 6:  # short words are too easily something else
        return None
    close = {part for known, part in table.items() if len(known) >= 5 and _differ_by_one(key, known)}
    return close.pop() if len(close) == 1 else None


def _table(words: Mapping[str, float], *, scale: bool = False) -> dict[str, _Part]:
    return {
        normalise(word): _Part(times=int(value)) if scale else _Part(plus=value)
        for group, value in words.items()
        for word in group.split()
    }


_WORDS: dict[str, _Part] = {
    **_table(_ENGLISH),
    **_table(_ENGLISH_SCALES, scale=True),
    **_table({group: n for n, group in enumerate(_HINDI.split("|"), 1)}),
    **_table({"डेढ़": 1.5, "ढाई": 2.5, "आधा": 0.5}),
    **_table(_HINDI_SCALES, scale=True),
    **{normalise(word): _Part(shift=shift) for word, shift in _HINDI_SHIFTS.items()},
}
_LATIN: dict[str, _Part] = {
    **_table(_LATIN_HINDI),
    **_table({"dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5}),
    **_table(_LATIN_HINDI_SCALES, scale=True),
    **{word: _Part(shift=shift) for word, shift in _LATIN_HINDI_SHIFTS.items()},
}
_LATIN_NEEDS = {*_LATIN_HINDI_SCALES, "lakh", "lac", "crore"}


def _digits(text: str) -> float:
    """ "50.000" is fifty thousand, because nobody writes three zeros after a decimal point."""
    if re.fullmatch(r"\d{1,3}(?:\.000)+", text):
        text = text.replace(".", "")
    return float(text.replace(",", ""))


def _part(tokens: Sequence[Token], index: int) -> _Part | None:
    text = tokens[index].text
    if text[0].isdigit():
        return _Part(plus=_digits(text))
    if is_tamil(text):
        return _tamil(text)
    if part := _WORDS.get(text):
        return part
    if text in _LATIN:
        later = [token.text for token in tokens[index : index + 4]]
        followed = next((word for word in later if word in _LATIN_NEEDS), None)
        between = later[: later.index(followed)] if followed else []
        return _LATIN[text] if followed and all(w in _LATIN or w in _WORDS for w in between) else None
    return None


def _continues(before: _Part, part: _Part, *, in_digits: bool) -> bool:
    """Is this still the same number? "twenty five" is, "five two thousand" are the day and the year of a date."""
    if part.times or before.times or before.shift:
        return True
    if in_digits:
        return False
    if before.plus >= 100:
        return part.plus < (1000 if before.plus >= 1000 else 100)
    is_ten = before.plus in range(20, 100, 10)
    return is_ten and (part.plus < 10 or (part.plus >= 1000 and part.plus < 10_000))


def _sum(parts: Sequence[_Part]) -> float:
    """ "two lakh fifty thousand five hundred" is 2 * 100,000 + 50 * 1,000 + 5 * 100."""
    total = current = shift = 0.0
    for part in parts:
        if part.shift:
            shift = part.shift
        elif part.times:
            current = (current or 1) + shift
            shift = 0
            if part.times == 100:
                current *= 100
            else:
                total, current = total + current * part.times, 0
        elif part.plus >= 1000 and 20 <= current <= 90:  # இருபத்தி ஐந்தாயிரம்: twenty, five thousand
            total, current = total + current * 1000 + part.plus, 0
        else:
            current, shift = current + part.plus + shift, 0
    return total + current


def find_numbers(tokens: Sequence[Token]) -> Iterator[Number]:
    """All numbers from left to right."""
    index = 0
    while index < len(tokens):
        first = index
        parts: list[_Part] = []
        while index < len(tokens) and (part := _part(tokens, index)):
            if parts and not _continues(parts[-1], part, in_digits=tokens[index].is_number):
                break
            parts.append(part)
            index += 1
            is_and = part.times and index + 1 < len(tokens) and tokens[index].text == "and"
            if is_and and _part(tokens, index + 1):  # "two hundred and fifty"
                index += 1
        if parts and not all(part.shift for part in parts):
            yield Number(round(_sum(parts), 2), first, index - 1)
        index = max(index, first + 1)
