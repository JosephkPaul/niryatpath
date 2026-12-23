"""Numbers and dates on business papers. A program reads them, never a model."""

from __future__ import annotations

import re
from datetime import date

from niryat_api.assistant.understanding.amounts import exchange_rates

#: A number with separators, such as 18,500.00 or 12,34,567 or 18.500,00, but not a part of a date.
_NUMBER = re.compile(
    r"(?<!\d)(?<!\d[.,/-])(?:\d{1,3}(?:[.,']\d{2,3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?)(?!\d|[.,/-]\d)"
)
_WEIGHT = re.compile(
    r"(\d[\d.,' ]*)\s*(kgs?|kilos?|kilograms?|mts?|tons?|tonnes?|quintals?|gms?|grams?|g)?\b\.?",
    re.IGNORECASE,
)
_KILOS = {"k": 1.0, "m": 1000.0, "t": 1000.0, "q": 100.0, "g": 0.001}

_SIGNS = {"€": "EUR", "₹": "INR", "$": "USD", "£": "GBP"}
_CURRENCY_WORDS = {
    "EURO": "EUR", "EUROS": "EUR", "RS": "INR", "RUPEES": "INR", "DOLLAR": "USD", "DOLLARS": "USD", "POUNDS": "GBP",
}  # fmt: skip

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = rf"(?:{'|'.join(_MONTHS)})[a-z]*"
_YEAR = r"(\d{4}|\d{2})(?!\d)"
_DATES = (
    re.compile(r"(?<!\d)(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})(?!\d)"),
    re.compile(rf"(?<!\d)(?P<d>\d{{1,2}})\s?[./-]\s?(?P<m>\d{{1,2}})\s?[./-]\s?(?P<y>{_YEAR})"),
    re.compile(
        rf"(?<!\d)(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[\s./-]*(?P<m>{_MONTH})[\s.,/'-]*(?P<y>{_YEAR})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?P<m>{_MONTH})[\s.]*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[\s,]+(?P<y>{_YEAR})", re.IGNORECASE
    ),
)


def to_number(written: str) -> float | None:
    """The value of "18,500.00", "12,34,567", "18.500,00" or "4.5"."""
    plain = written.replace("'", "").strip().rstrip(".,")
    if not re.fullmatch(r"\d[\d.,]*", plain):
        return None
    last = max(plain.rfind("."), plain.rfind(","))
    if last < 0:
        return float(plain)
    sign, decimals = plain[last], len(plain) - last - 1
    # In India and in English papers a comma before three digits groups them, and a point starts the decimals.
    is_group = plain.count(sign) > 1 or (sign == "," and decimals == 3)
    whole = re.sub(r"[.,]", "", plain[:last])
    return float(whole + plain[last + 1 :]) if is_group else float(f"{whole}.{plain[last + 1 :]}")


def numbers_in(text: str) -> list[float]:
    return [value for match in _NUMBER.finditer(text) if (value := to_number(match[0])) is not None]


def kilos_in(text: str) -> float | None:
    """The first weight in a text. Without a unit it counts as kilograms."""
    for match in _WEIGHT.finditer(text):
        value = to_number(match[1].strip())
        if value:
            return round(value * _KILOS[(match[2] or "kg")[0].lower()], 3)
    return None


def currency_in(text: str) -> str:
    """The ISO code of the first currency that a text names."""
    known = exchange_rates()
    for match in re.finditer(r"[€₹$£]|[A-Za-z]{2,7}", text):
        word = match[0].upper()
        code = _SIGNS.get(word) or _CURRENCY_WORDS.get(word, word)
        if code in known and (word in _SIGNS or word in _CURRENCY_WORDS or match[0].isupper()):
            return code
    return ""


def date_in(text: str) -> date | None:
    """The first date in a text. 03/04/2026 is the third of April, as in India and Europe."""
    found = [match for pattern in _DATES if (match := pattern.search(text))]
    for match in sorted(found, key=lambda match: match.start()):
        month = match["m"].lower()[:3]
        year, day = int(match["y"]), int(match["d"])
        number = _MONTHS.index(month) + 1 if month in _MONTHS else int(month)
        if number > 12 >= day:
            number, day = day, number  # written in the American way
        try:
            return date(year + 2000 if year < 100 else year, number, day)
        except ValueError:
            continue
    return None
