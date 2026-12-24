"""Money, weight, shares, codes, dates and invoice numbers. Only code reads them, because one wrong digit is a wrong answer."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from datetime import date
from functools import cache

from tradecore.hs import digits
from tradecore.reference import FX, data_dir, load_rules, read_csv

from niryat_api.assistant.understanding.lexicon import Lexicon
from niryat_api.assistant.understanding.message import Message
from niryat_api.assistant.understanding.numbers import Number
from niryat_api.assistant.understanding.tokens import Token, normalise, split

_CURRENCIES: Lexicon[str] = Lexicon(
    {
        "EUR": "eur, euro, euros, yuro, यूरो, युरो, யூரோ, யுரோ, யூரோஸ்",
        "INR": "inr, rs, rupee, rupees, rupaye, rupay, rupaiya, rupya, रुपए, रुपये, रुपय, रूपये, रूपए, रुपया, रु, ரூபாய், ரூபா, ருபாய்",
        "USD": "usd, dollar, dollars, डॉलर, டாலர்",
    }
)
_SYMBOLS = {"€": "EUR", "₹": "INR", "$": "USD"}
_WEIGHTS: Lexicon[float] = Lexicon(
    {
        1.0: "kg, kgs, kilo, kilos, kilogram, kilograms, किलो, किलोग्राम, केजी, கிலோ, கிலோகிராம், கேஜி",
        100.0: "quintal, quintals, क्विंटल, குவிண்டால்",
        1000.0: "tonne, tonnes, ton, tons, mt, टन, டன், டன்கள்",
    }
)
_PERCENT = {"%", "percent", "percentage", "pct", "प्रतिशत", "परसेंट", "फीसदी", "pratishat"}
_PER = {"per", "each", "apiece", "प्रति", "हर", "ஒவ்வொரு", "ஒன்றுக்கு", "piece", "पीस", "பீஸ்"}
_PACKS = {
    "bag",
    "bags",
    "pack",
    "packs",
    "packet",
    "packets",
    "box",
    "boxes",
    "carton",
    "cartons",
    "sack",
    "sacks",
}


@cache
def exchange_rates() -> dict[str, float]:
    """Units of a currency for one euro, from the reference rates of the European Central Bank."""
    rows = read_csv(data_dir() / "reference" / FX)
    return {"EUR": 1.0} | {row["currency"]: float(row["per_eur"]) for row in rows}


def in_euro(amount: float, currency: str) -> float:
    """Euro stay as they are. Other currencies are converted and rounded, because the rate changes every day."""
    return amount if currency == "EUR" else float(round(amount / exchange_rates()[currency]))


def _currency_at(message: Message, index: int) -> str:
    if not 0 <= index < len(message.tokens):
        return ""
    if symbol := _SYMBOLS.get(message.word(index)):
        return symbol
    found = _CURRENCIES.at(message.tokens, index)
    return found.entry if found else ""


def _weight_at(message: Message, index: int) -> float:
    found = _WEIGHTS.at(message.tokens, index) if 0 <= index < len(message.tokens) else None
    return found.entry if found else 0


def _is_rate(message: Message, first: int, last: int) -> bool:
    """ "5 euro per piece" and "ஒரு கிலோ 500 ரூபாய்" are prices for one unit, not the value of a shipment."""
    around = [*message.words(first - 2, first - 1), *message.words(last + 1, last + 2)]
    one_kilo = bool(_weight_at(message, first - 1)) and message.word(first - 2) in {
        "ஒரு",
        "एक",
        "ek",
        "a",
        "one",
    }
    per_kilo = message.word(last + 1) == "/" and bool(_weight_at(message, last + 2))
    return one_kilo or per_kilo or not _PER.isdisjoint(around)


def _money(message: Message) -> Iterator[tuple[Number, float]]:
    used: set[int] = set()  # in "100 euro 5 tonnes" the euro belong to the 100 only
    for number in message.numbers:
        for unit in (number.last + 1, number.first - 1):
            currency = "" if unit in used else _currency_at(message, unit)
            if not currency:
                continue
            used.add(unit)
            first, last = min(unit, number.first), max(unit, number.last)
            if number.value > 0 and not _is_rate(message, first, last):
                yield number, in_euro(number.value, currency)
            break


def _kilos(message: Message) -> Iterator[tuple[Number, float]]:
    for number in message.numbers:
        unit = number.last + 1
        kilos = _weight_at(message, unit)
        is_pack = message.word(unit + 1) in _PACKS or _is_rate(message, number.first, unit)
        is_one = number.value == kilos == 1  # "one kilo for 500 rupees"
        if kilos and number.value > 0 and not is_pack and not is_one:
            yield number, number.value * kilos


def value_eur(message: Message) -> float | None:
    """The largest amount, because people name the price of one piece next to the value of the order."""
    value = max((amount for _, amount in _money(message)), default=None)
    return value if value is None or value <= 1e9 else None


def net_weight_kg(message: Message) -> float | None:
    return max((kilos for _, kilos in _kilos(message)), default=None)


def percentages(message: Message) -> list[float]:
    found = []
    for number in message.numbers:
        after = message.word(number.last + 1)
        if (after in _PERCENT or after.startswith(("சதவீத", "சதவிகித", "விழுக்காடு"))) and number.value <= 100:
            found.append(number.value)
    return found


def amount_tokens(message: Message) -> set[int]:
    """Positions of numbers with their units, so that nobody takes 120000 euro for the HS code 1200 00."""
    taken: set[int] = set()
    for number in message.numbers:
        around = [number.first - 1, number.last + 1]
        units = {i for i in around if _currency_at(message, i) or _weight_at(message, i)}
        if units:
            taken |= units | set(range(number.first, number.last + 1))
    return taken


def _weight_near(message: Message, number: Number) -> bool:
    return any(_weight_at(message, i) for i in (number.first - 1, number.last + 1))


def _currency_near(message: Message, number: Number) -> bool:
    return any(_currency_at(message, i) for i in (number.first - 1, number.last + 1))


def _has_other_unit(message: Message, number: Number) -> bool:
    """ "30 percent" is neither money nor a weight."""
    return message.word(number.last + 1) in _PERCENT


def is_amount_in(message: Message, amount: float, currency: str) -> float | None:
    """The amount in euro if the words really contain it. A model may name an amount, but never invent one."""
    if currency not in exchange_rates() or amount <= 0:
        return None
    free = [n for n in message.numbers if not _has_other_unit(message, n) and not _weight_near(message, n)]
    spoken = any(abs(number.value - amount) < 0.01 for number in free)
    return in_euro(amount, currency) if spoken else None


def is_weight_in(message: Message, kilos: float) -> float | None:
    """The same for a weight, which the words may give in kilos, quintals or tonnes."""
    free = [n for n in message.numbers if not _has_other_unit(message, n) and not _currency_near(message, n)]
    said = {number.value * unit for number in free for unit in (1, 100, 1000)}
    return kilos if kilos > 0 and any(abs(weight - kilos) < 0.01 for weight in said) else None


# --- codes, dates and invoice numbers -------------------------------------------------------------------------------

_HS_CODE = re.compile(r"(?<![\d.,/-])(\d{4}[ .]?\d{2}(?:[ .]?\d{2})?)(?![\d/-]|[.,]\d)")
_HS_WORD = re.compile(r"\b(hsn?|code|tariff)\b|कोड|குறியீ|கோட்")


def hs_code(message: Message) -> str:
    """Six or eight digits that are a heading of the tariff, unless they are an amount or a postal code."""
    taken = [(message.tokens[i].start, message.tokens[i].end) for i in amount_tokens(message)]
    for match in _HS_CODE.finditer(message.text):
        code: str = digits(match[1])
        if any(start < match.end() and match.start() < end for start, end in taken):
            continue
        if _HS_WORD.search(message.text) or any(
            rule["hsFrom"][:4] <= code[:4] <= rule["hsTo"][:4] for rule in load_rules()
        ):
            return code
    return ""


_MONTHS: Lexicon[int] = Lexicon(
    {
        1: "january, jan, जनवरी, ஜனவரி",
        2: "february, feb, फ़रवरी, பிப்ரவரி",
        3: "march, mar, मार्च, மார்ச்",
        4: "april, apr, अप्रैल, ஏப்ரல்",
        5: "may, मई, மே",
        6: "june, jun, जून, ஜூன்",
        7: "july, jul, जुलाई, ஜூலை",
        8: "august, aug, अगस्त, ஆகஸ்ட், ஆகஸ்டு",
        9: "september, sept, sep, सितंबर, सितम्बर, செப்டம்பர்",
        10: "october, oct, अक्टूबर, அக்டோபர்",
        11: "november, nov, नवंबर, नवम्बर, நவம்பர்",
        12: "december, dec, दिसंबर, दिसम्बर, டிசம்பர்",
    }
)
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_INDIAN_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")
_TODAY = re.compile(r"\btoday\b|\baaj\b|आज|இன்று|இன்னைக்கு|இன்றைய")
_ABOUT_DATE = re.compile(r"\b(invoice|date|dated|bill)\b|इनवॉइस|तारीख|बिल|இன்வாய்ஸ்|தேதி|பில்")


def _day(year: float, month: float, day: float) -> date | None:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def _nearest(month: int, day: float, today: date) -> date | None:
    """Without a year people mean the date that is closest to today."""
    days = filter(None, (_day(today.year + shift, month, day) for shift in (-1, 0, 1)))
    return min(days, key=lambda found: abs((found - today).days), default=None)


def invoice_date(message: Message, today: date) -> date | None:
    text = message.text
    if match := _ISO_DATE.search(text):
        return _day(*map(int, match.groups()))
    if match := _INDIAN_DATE.search(text):
        day, month, year = map(int, match.groups())
        return _day(year, month, day)
    for name in _MONTHS.find(message.tokens):
        before = [n for n in message.numbers if n.last in (name.first - 1, name.first - 2)]
        after = [n for n in message.numbers if n.first in (name.last + 1, name.last + 2)]
        years = [n for n in message.numbers if 2020 <= n.value <= 2100 and n.first > name.first]
        days = [n for n in [*before, *after] if 1 <= n.value <= 31]
        if days and years:
            return _day(years[0].value, name.entry, days[0].value)
        if days:
            return _nearest(name.entry, days[0].value, today)
    if _TODAY.search(text) and (message.length <= 4 or _ABOUT_DATE.search(text)):
        return today
    return None


_ID = r"([A-Za-z0-9][\w/-]*\d[\w/-]*|\d+)"
_INVOICE = re.compile(
    r"(?:\binvoice|\binv\b\.?|\bbill\b|इनवॉइस|इन्वॉइस|बिल|இன்வாய்ஸ்|இன்வாய்சு|பில்)\s*"
    r"(?:no\b\.?|number|num\b|nambar|#|नंबर|नम्बर|संख्या|எண்|நம்பர்)?\s*(?:is|hai|है|:|-)?\s*" + _ID,
    re.IGNORECASE,
)
_ONLY_ID = re.compile(r"\s*([A-Za-z]+[/ -]?\d[\w/-]*|\d+[/-][\w/-]+)\s*[.]?\s*")


def speaks_of_invoice(message: Message) -> bool:
    return bool(_INVOICE.search(message.original))


def invoice_number(message: Message) -> str:
    """After the word "invoice", or when the message is nothing but a number such as "INV-7/2026"."""
    if match := _ONLY_ID.fullmatch(message.original):
        code, rest = match[1], ""
    elif match := _INVOICE.search(message.original):
        code, rest = match[1], message.original[match.end(1) :]
    else:
        return ""
    is_date = _INDIAN_DATE.fullmatch(code) or _ISO_DATE.fullmatch(code)
    return (
        ""
        if is_date or _has_unit(split(normalise(code))) or _has_unit(split(normalise(rest))[:1])
        else code[:60]
    )


def _has_unit(tokens: Sequence[Token]) -> bool:
    """ "EUR 500", "20 kg" and "5 December" are not the number of an invoice."""
    return any(
        _CURRENCIES.at(tokens, i) or _WEIGHTS.at(tokens, i) or _MONTHS.at(tokens, i)
        for i in range(len(tokens))
    )
