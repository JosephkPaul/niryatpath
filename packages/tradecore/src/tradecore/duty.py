"""Grammar and arithmetic for customs-duty expressions such as ``10.2 + 93.1 EUR/100 kg MAX 18.9``.

About 89 % of EU lines are a plain percentage. The rest combine percentages with amounts per kilogram,
hectolitre or piece, sometimes with a floor or a ceiling. Money is always ``Decimal``: customs duty is
rounded by law, and binary floats would drift.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from fractions import Fraction

ZERO = Decimal(0)
HUNDRED = Decimal(100)
CENT = Decimal("0.01")


class Flag(StrEnum):
    """Parts of a duty that depend on facts outside the schedule."""

    AGRICULTURAL_COMPONENT = "agricultural_component"
    SUGAR_DUTY = "additional_sugar_duty"
    FLOUR_DUTY = "additional_flour_duty"
    ENTRY_PRICE = "entry_price_system"
    UNPARSED = "unparsed"


@dataclass(frozen=True, slots=True)
class Term:
    """One additive component. ``unit`` is ``%`` for ad valorem, else the unit the amount is charged per."""

    rate: Decimal
    unit: str = "%"
    per: Decimal = Decimal(1)
    currency: str = "EUR"

    @property
    def is_ad_valorem(self) -> bool:
        return self.unit == "%"

    def scaled(self, share: Fraction) -> Term:
        """Keep ``share`` of the rate, rounded as Annex 2-A, Section A, paragraph 5 requires.

        ``share`` is a fraction because 5.7 % x 5/6 is exactly 4.75 and must round up to 4.8. A decimal
        5/6 is slightly too small and would give 4.7.
        """
        if share == 1:
            return self
        exact = Fraction(self.rate) * share
        quantum = Decimal("0.1") if self.is_ad_valorem else CENT
        rate = (Decimal(exact.numerator) / exact.denominator).quantize(quantum, ROUND_HALF_UP)
        return Term(rate, self.unit, self.per, self.currency)

    def amount(self, value: Decimal, quantities: dict[str, Decimal]) -> Decimal:
        if self.is_ad_valorem:
            return value * self.rate / HUNDRED
        if self.unit not in quantities:
            raise MissingQuantityError(self.unit)
        return self.rate * quantities[self.unit] / self.per

    def __str__(self) -> str:
        if self.is_ad_valorem:
            return f"{self.rate.normalize():f} %"
        per = "" if self.per == 1 else f"{self.per.normalize():f} "
        return f"{self.rate.normalize():f} {self.currency}/{per}{self.unit}"


class MissingQuantityError(ValueError):
    """Raised when a specific duty needs a quantity (e.g. net kg) the caller did not provide."""

    def __init__(self, unit: str) -> None:
        super().__init__(f"This duty is charged per {unit}; provide the quantity in {unit}.")
        self.unit = unit


@dataclass(frozen=True, slots=True)
class Duty:
    raw: str
    terms: tuple[Term, ...] = ()
    minimum: tuple[Term, ...] = ()
    maximum: tuple[Term, ...] = ()
    flags: frozenset[Flag] = field(default_factory=frozenset)

    @property
    def ad_valorem(self) -> Decimal:
        return sum((t.rate for t in self.terms if t.is_ad_valorem), ZERO)

    @property
    def is_simple(self) -> bool:
        """True when the duty is only a percentage, so no weight or volume is needed."""
        return (
            not self.flags
            and not self.minimum
            and not self.maximum
            and all(t.is_ad_valorem for t in self.terms)
        )

    @property
    def is_free(self) -> bool:
        return not self.flags and all(t.rate == 0 for t in self.terms)

    @property
    def units_needed(self) -> frozenset[str]:
        every = (*self.terms, *self.minimum, *self.maximum)
        return frozenset(t.unit for t in every if not t.is_ad_valorem)

    def scaled(self, ad_valorem_share: Fraction, specific_share: Fraction) -> Duty:
        def apply(terms: tuple[Term, ...]) -> tuple[Term, ...]:
            return tuple(t.scaled(ad_valorem_share if t.is_ad_valorem else specific_share) for t in terms)

        if ad_valorem_share == 1 and specific_share == 1:
            return self
        duty_free = ad_valorem_share == 0 and specific_share == 0
        return Duty(
            raw="0" if duty_free else self.raw,
            terms=(Term(ZERO),) if duty_free else apply(self.terms),
            minimum=() if duty_free else apply(self.minimum),
            maximum=() if duty_free else apply(self.maximum),
            flags=frozenset() if duty_free else self.flags,
        )

    def amount(self, value: Decimal, quantities: dict[str, Decimal] | None = None) -> Decimal:
        """Duty payable on a customs value, in the currency of the value, rounded to the cent."""
        available = quantities or {}

        def total(terms: tuple[Term, ...]) -> Decimal:
            return sum((t.amount(value, available) for t in terms), ZERO)

        due = total(self.terms)
        if self.minimum:
            due = max(due, total(self.minimum))
        if self.maximum:
            due = min(due, total(self.maximum))
        return due.quantize(CENT, ROUND_HALF_UP)

    def __str__(self) -> str:
        if Flag.ENTRY_PRICE in self.flags and not self.terms:
            return "Entry price system"
        text = " + ".join(str(t) for t in self.terms) or "Free"
        if self.minimum:
            text += " MIN " + " + ".join(str(t) for t in self.minimum)
        if self.maximum:
            text += " MAX " + " + ".join(str(t) for t in self.maximum)
        if Flag.AGRICULTURAL_COMPONENT in self.flags:
            text += " + agricultural component"
        return "Free" if self.is_free else text


_NUMBER = r"\d+(?:\.\d+)?"
_SPECIFIC = re.compile(
    rf"^(?P<rate>{_NUMBER})\s*EUR\s*/\s*(?:(?P<per>[\d,]+)\s*)?(?P<unit>[a-zA-Z%²][^+]*)$", re.IGNORECASE
)
_BARE_EUR = re.compile(rf"^(?P<rate>{_NUMBER})\s*EUR$", re.IGNORECASE)
_PERCENT = re.compile(rf"^(?P<rate>{_NUMBER})\s*%?$")
_INDIAN = re.compile(
    rf"^(?P<pct>{_NUMBER})\s*%?\s*(?:or|of)\s*(?P<rest>(?:Rs\.?|Re\.?).*?)\s*which\s?ever\s+is\s+(?P<mode>higher|highest|lower)$",
    re.IGNORECASE,
)
_RUPEE = re.compile(
    r"(?:Rs|Re)\.?\s*(?P<rate>[\d,]+(?:\.\d+)?)\s*(?:/-)?\s*(?:/|per)\s*(?:(?P<per>[\d,]+)\s*)?(?P<unit>[A-Za-z][\w.]*)",
    re.IGNORECASE,
)
_UNIT_ALIASES = {"kg": "kg", "hl": "hl", "p/st": "piece", "sq.mtr.": "m2", "sq.mtr": "m2", "m²": "m2"}


def _unit(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw).strip().rstrip(".")
    return _UNIT_ALIASES.get(text.lower(), _UNIT_ALIASES.get(text.lower() + ".", text))


def _terms(text: str, fallback_unit: Term | None = None) -> tuple[list[Term], set[Flag]]:
    terms: list[Term] = []
    flags: set[Flag] = set()
    for part in (p.strip() for p in re.split(r"\+", text)):
        if not part:
            continue
        symbol = part.upper().replace(" ", "")
        if symbol == "EA":
            flags.add(Flag.AGRICULTURAL_COMPONENT)
        elif symbol == "ADSZ":
            flags.add(Flag.SUGAR_DUTY)
        elif symbol == "ADFM":
            flags.add(Flag.FLOUR_DUTY)
        elif match := _PERCENT.match(part):
            terms.append(Term(Decimal(match["rate"])))
        elif match := _SPECIFIC.match(part):
            per = Decimal(match["per"].replace(",", "")) if match["per"] else Decimal(1)
            terms.append(Term(Decimal(match["rate"]), _unit(match["unit"]), per))
        elif (match := _BARE_EUR.match(part)) and fallback_unit is not None:
            # "11.2 MIN 22 EUR MAX 56 EUR/100 kg": the unit is written once, after the last amount.
            terms.append(Term(Decimal(match["rate"]), fallback_unit.unit, fallback_unit.per))
        else:
            flags.add(Flag.UNPARSED)
    return terms, flags


def _parse_rupee_alternative(raw: str) -> Duty | None:
    """India's compound rates: ``20 % or Rs. 255 per piece whichever is higher``."""
    match = _INDIAN.match(raw)
    if not match:
        return None
    specific = tuple(
        Term(
            Decimal(m["rate"].replace(",", "")),
            _unit(m["unit"]),
            Decimal(m["per"].replace(",", "")) if m["per"] else Decimal(1),
            "INR",
        )
        for m in _RUPEE.finditer(match["rest"])
    )
    if not specific:
        return None
    percent = (Term(Decimal(match["pct"])),)
    if match["mode"].lower() == "lower":
        return Duty(raw, percent, maximum=specific[:1])
    # Two rupee floors ("whichever is highest") occur on three lines; the first is the binding unit.
    flags = frozenset({Flag.UNPARSED}) if len(specific) > 1 else frozenset()
    return Duty(raw, percent, minimum=specific[:1], flags=flags)


def parse_duty(raw: str) -> Duty:
    """Parse a base rate. Anything not understood is flagged, never silently dropped."""
    text = re.sub(r"\s+", " ", raw).strip()
    if text.lower().startswith("entry price"):
        return Duty(text, flags=frozenset({Flag.ENTRY_PRICE}))
    if rupee := _parse_rupee_alternative(text):
        return rupee
    if match := _RUPEE.fullmatch(text):
        per = Decimal(match["per"].replace(",", "")) if match["per"] else Decimal(1)
        return Duty(text, (Term(Decimal(match["rate"].replace(",", "")), _unit(match["unit"]), per, "INR"),))

    body, *bounds = re.split(r"\b(MIN|MAX)\b", text)
    segments: dict[str, str] = {"BASE": body}
    for keyword, value in zip(bounds[::2], bounds[1::2], strict=False):
        segments[keyword] = value
    last_specific = next(
        (t for seg in reversed(list(segments.values())) for t in _terms(seg)[0] if not t.is_ad_valorem), None
    )
    parsed = {key: _terms(value, last_specific) for key, value in segments.items()}
    flags: set[Flag] = set().union(*(f for _, f in parsed.values()))
    return Duty(
        raw=text,
        terms=tuple(parsed["BASE"][0]),
        minimum=tuple(parsed.get("MIN", ([], set()))[0]),
        maximum=tuple(parsed.get("MAX", ([], set()))[0]),
        flags=frozenset(flags),
    )
