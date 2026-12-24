"""How each duty falls, year by year, once the agreement enters into force.

Source: Annex 2-A, Sections A, C (EU schedule) and D (India's schedule).
"Year 1" runs from the date of entry into force (EIF) to 31 December of the same year; every later year
is a calendar year (Annex 2-A, Section A, paragraph 3).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from fractions import Fraction

from tradecore.duty import Duty, Term, parse_duty

ONE = Fraction(1)
ZERO = Fraction(0)


class Treatment(StrEnum):
    """What a business should understand about the line, independent of the arithmetic."""

    DUTY_FREE = "duty_free"
    PHASED = "phased"
    REDUCED = "reduced"
    QUOTA = "quota"
    EXCLUDED = "excluded"
    GSP_LEVEL = "gsp_level"


@dataclass(frozen=True, slots=True)
class Staging:
    category: str
    treatment: Treatment
    explanation: str
    explanation_hi: str
    free_from_year: int | None = None
    treaty_ref: str = "Annex 2-A"


@dataclass(frozen=True, slots=True)
class YearRate:
    year: int
    starts: date
    ends: date
    duty: Duty
    in_preference: bool


_EQUAL_STAGES = {"B3": 4, "B5": 6, "B7": 8, "E5": 6, "E7": 8, "E10": 11}
_REDUCE_TO = re.compile(
    r"^R(?P<x>\d+) to (?P<z>[\d.]+) %(?P<late> \(commencing from 6th year\))?$", re.IGNORECASE
)


def agreement_year(on: date, entry_into_force: date) -> int:
    """Return 0 before entry into force, then 1, 2, 3 ... as the annex counts them."""
    if on < entry_into_force:
        return 0
    return on.year - entry_into_force.year + 1


def year_bounds(year: int, entry_into_force: date) -> tuple[date, date]:
    calendar = entry_into_force.year + year - 1
    start = entry_into_force if year == 1 else date(calendar, 1, 1)
    return start, date(calendar, 12, 31)


def _round_pct(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.1"), ROUND_HALF_UP)


def describe(category: str) -> Staging:
    """Explain a staging category in plain English and Hindi."""
    cat = category.strip()
    if cat in ("A", "EIF"):
        text = "Duty-free from the first day the agreement is in force."
        return Staging(cat, Treatment.DUTY_FREE, text, "समझौता लागू होने के पहले दिन से शुल्क-मुक्त।", 1)
    base = cat.removeprefix("GSP-")
    if base in _EQUAL_STAGES:
        stages = _EQUAL_STAGES[base]
        text = f"Duty is removed in {stages} equal yearly cuts and is zero from 1 January of year {stages}."
        text_hi = f"शुल्क {stages} बराबर सालाना कटौतियों में हटता है और वर्ष {stages} की 1 जनवरी से शून्य है।"
        if cat.startswith("GSP-"):
            text += " If today's GSP rate is lower than the staged rate, the GSP rate applies until the end of year 7."
            text_hi += " अगर आज की GSP दर इससे कम है, तो वर्ष 7 के अंत तक GSP दर लागू रहती है।"
        return Staging(cat, Treatment.PHASED, text, text_hi, stages)
    if cat in ("X", "EL"):
        text = "Excluded: the normal most-favoured-nation duty continues to apply."
        return Staging(cat, Treatment.EXCLUDED, text, "समझौते से बाहर: सामान्य शुल्क बना रहेगा।")
    if cat == "TR GSP":
        text = "Duty falls to the EU's GSP level as applied on 1 January 2025."
        return Staging(cat, Treatment.GSP_LEVEL, text, "शुल्क 1 जनवरी 2025 की EU की GSP दर तक घटता है।")
    if cat == "TR EP":
        text = "The percentage duty is removed at once; the entry-price duty stays if the import price is too low."
        text_hi = "प्रतिशत वाला शुल्क तुरंत हट जाता है। आयात मूल्य बहुत कम हो, तो प्रवेश-मूल्य शुल्क लगता है।"
        return Staging(cat, Treatment.REDUCED, text, text_hi)
    if cat in ("TR EA", "TR EA-HSC"):
        text = "The percentage duty is removed at once; the specific duty stays."
        text_hi = "प्रतिशत वाला शुल्क तुरंत हट जाता है। वज़न या मात्रा वाला शुल्क बना रहता है।"
        return Staging(cat, Treatment.REDUCED, text, text_hi)
    if match := re.match(r"^TR of (\d+) %$", cat):
        text = f"Duty is cut by {match[1]} % of the base rate from the first day."
        return Staging(cat, Treatment.REDUCED, text, f"पहले दिन से शुल्क मूल दर से {match[1]} % कम हो जाता है।")
    if cat.upper().startswith("TEP 10"):
        text = "No change for five years, then six equal yearly cuts; duty-free from 1 January of year 11."
        text_hi = "पाँच साल तक बदलाव नहीं, फिर छह बराबर सालाना कटौतियाँ। वर्ष 11 की 1 जनवरी से शुल्क-मुक्त।"
        return Staging(cat, Treatment.PHASED, text, text_hi, 11)
    if cat in ("AB 10", "AB 7"):
        years = int(cat.split()[1])
        text = f"The duty drops to 75 % at once, then in equal yearly cuts to 40 % by 1 January of year {years + 1}."
        text_hi = (
            f"शुल्क तुरंत 75 % रह जाता है, फिर वर्ष {years + 1} की 1 जनवरी तक सालाना कटौतियों में 40 % तक घटता है।"
        )
        return Staging(cat, Treatment.REDUCED, text, text_hi)
    if match := _REDUCE_TO.match(cat):
        first = "after a five-year wait, " if match["late"] else ""
        text = f"Duty falls in equal yearly cuts, {first}to {match['z']} % by 1 January of year {int(match['x']) + 1}."
        first_hi = "पाँच साल बाद " if match["late"] else ""
        text_hi = f"शुल्क {first_hi}सालाना कटौतियों में वर्ष {int(match['x']) + 1} की 1 जनवरी तक {match['z']} % तक घटता है।"
        return Staging(cat, Treatment.REDUCED, text, text_hi)
    text = (
        "A quota applies: a set volume enters at the lower rate, and anything above it pays the normal duty."
    )
    text_hi = "कोटा लागू है: तय मात्रा पर कम शुल्क लगता है। उससे ऊपर की मात्रा पर सामान्य शुल्क लगता है।"
    treaty_ref = "Annex 2-A, Sections B to D; Annex 2-B for steel"
    return Staging(cat, Treatment.QUOTA, text, text_hi, treaty_ref=treaty_ref)


def remaining_share(category: str, year: int) -> Fraction | None:
    """Share of the percentage duty that is left in agreement year ``year``.

    None means the category is not a simple share: a quota, a fixed target rate or no commitment.
    """
    cat = category.strip()
    if year < 1:
        return None
    if cat in ("A", "EIF", "TR EP", "TR EA", "TR EA-HSC"):
        return ZERO
    plain = cat.removeprefix("GSP-")
    if plain in _EQUAL_STAGES:
        return max(ZERO, ONE - Fraction(year, _EQUAL_STAGES[plain]))
    if match := re.match(r"^TR of (\d+) %$", cat):
        return ONE - Fraction(int(match[1]), 100)
    if cat.upper().startswith("TEP 10"):
        return None if year < 6 else max(ZERO, ONE - Fraction(year - 5, 6))
    return None


def rate_in_year(base: Duty, category: str, year: int) -> tuple[Duty, bool]:
    """Return (duty, is_preferential) for an originating good in agreement year ``year``.

    Quota lines return the out-of-quota duty: promising the in-quota rate would overstate the saving.
    """
    cat = category.strip()
    share = remaining_share(cat, year)
    if share is not None:
        # "TR EP" and "TR EA" remove only the percentage; the amount per kilogram stays.
        keeps_specific = cat.startswith(("TR EP", "TR EA"))
        return base.scaled(share, ONE if keeps_specific else share), True
    if year < 1:
        return base, False
    if cat in ("AB 10", "AB 7"):
        # Spirits: the annex sets the duty itself (150 % falls to 75 %, then 40 %), not a share of the base.
        span = int(cat.split()[1])
        pct = _round_pct(Decimal(75) - Decimal(35) * min(year - 1, span) / span)
        return Duty(raw=f"{pct}", terms=(Term(pct),)), True
    if match := _REDUCE_TO.match(cat):
        return _reduce_to(base, Decimal(match["z"]), int(match["x"]), year, late=bool(match["late"]))
    return base, False


def _reduce_to(base: Duty, target: Decimal, x: int, year: int, *, late: bool) -> tuple[Duty, bool]:
    """``Rx to z %``: (x+1) equal steps from the base rate down to z per cent."""
    start = base.ad_valorem
    if target >= start:
        return base, False
    steps, done = x + 1, year
    if late:
        steps, done = 6, year - 5
        if done < 1:
            return base, False
    pct = _round_pct(start - (start - target) * min(done, steps) / steps)
    return Duty(raw=f"{pct}", terms=(Term(pct),), flags=base.flags), True


def timeline(base_rate: str, category: str, entry_into_force: date, years: int = 11) -> list[YearRate]:
    """The duty for each agreement year, ready to chart or to store as a fact table."""
    base = parse_duty(base_rate)
    rows: list[YearRate] = []
    for year in range(1, years + 1):
        start, end = year_bounds(year, entry_into_force)
        duty, preferential = rate_in_year(base, category, year)
        rows.append(YearRate(year, start, end, duty, preferential))
    return rows
