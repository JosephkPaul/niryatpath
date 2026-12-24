"""What Indian exporters pay today: the EU's Generalised Scheme of Preferences (GSP).

Many Indian goods already enter below the full duty, so the honest saving is measured against the GSP
rate where one applies. Two regulations decide it:

* Regulation (EU) No 978/2012, Articles 7 and 34 and Annex V: which products get a reduction, and how much.
* Regulation (EU) 2025/1909: sections suspended ("graduated") for India from 2026 to 2028.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum
from fractions import Fraction
from pathlib import Path

from tradecore.duty import Duty, Term

INDIA_SUSPENDED_2026_2028 = frozenset(
    {"S-5", "S-6a", "S-7a", "S-7b", "S-11a", "S-13", "S-14", "S-15a", "S-15b", "S-16", "S-17a", "S-17b"}
)
CLOTHING_AND_TEXTILES = frozenset({"S-11a", "S-11b"})
_CODE = re.compile(r"(ex )?(\d{4}(?: \d{2}){0,2})(?: to (\d{4}(?: \d{2}){0,2}))?")


class GspStatus(StrEnum):
    REDUCED = "reduced"
    DUTY_FREE = "duty_free"
    SUSPENDED = "suspended"
    NOT_COVERED = "not_covered"


@dataclass(frozen=True, slots=True)
class GspEntry:
    """One product group in Annex V. ``partial`` marks "ex" codes, where only part of the code is covered.

    ``older_share`` is set when an older scheme charges less, as a share of the normal duty (see ``gsp_older``).
    """

    section: str
    low: str
    high: str
    sensitive: bool
    partial: bool = False
    older_share: Decimal | None = None
    older_is_sure: bool = True

    def matches(self, code: str) -> bool:
        return code[: len(self.low)] >= self.low and code[: len(self.high)] <= self.high


@dataclass(frozen=True, slots=True)
class GspRate:
    status: GspStatus
    duty: Duty
    section: str | None
    note: str
    note_hi: str


def _codes(cell: str) -> Iterator[tuple[str, str, bool]]:
    if chapter := re.fullmatch(r"(ex )?Chapter (\d{1,2})", cell):
        yield chapter[2].zfill(2), chapter[2].zfill(2), bool(chapter[1])
        return
    for partial, low, high in _CODE.findall(cell):
        first = low.replace(" ", "")
        yield first, (high.replace(" ", "") or first), bool(partial)


def parse_annex_v(path: Path) -> Iterator[GspEntry]:
    """Read Annex V from the official XHTML.

    Merged cells mean that a section, or an S/NS mark, is written once and applies to the rows below it.
    """
    text = path.read_text(encoding="utf-8")
    start = text.index("ANNEX V<")
    annex = text[start : text.index("ANNEX VI<", start)]
    section, sensitive = "", False
    for row in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", annex):
        raw = re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", row)
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in raw]
        if not cells or cells[0] == "Section":
            continue
        if re.fullmatch(r"S-\d+[ab]?", cells[0]):
            section = cells[0]
        marked = cells[-1] in ("S", "NS")
        if marked:
            sensitive = cells[-1] == "S"
        for cell in cells[:-2] if marked else cells[:1]:
            for low, high, partial in _codes(cell):
                yield GspEntry(section, low, high, sensitive, partial)


def find_entry(entries: Iterable[GspEntry], code: str) -> GspEntry | None:
    """The most specific entry wins: a CN8 line overrides its heading, a heading overrides its chapter."""
    matches = [entry for entry in entries if entry.matches(code)]
    return max(matches, key=lambda e: len(e.low), default=None)


def current_rate(entries: Iterable[GspEntry], code: str, mfn: Duty) -> GspRate:
    """The GSP duty India can claim in 2026-2028 for one tariff line."""
    entry = find_entry(entries, code)
    if entry is None:
        note = "Not covered by GSP: the normal duty applies."
        return GspRate(GspStatus.NOT_COVERED, mfn, None, note, "GSP में शामिल नहीं: सामान्य शुल्क लागू है।")
    if entry.section in INDIA_SUSPENDED_2026_2028:
        note = f"GSP is suspended for India in section {entry.section} until the end of 2028."
        note_hi = f"खंड {entry.section} में भारत के लिए GSP 2028 के अंत तक निलंबित है।"
        return GspRate(GspStatus.SUSPENDED, mfn, entry.section, note, note_hi)
    if mfn.is_free:
        note = "Already duty-free for everyone."
        return GspRate(GspStatus.DUTY_FREE, mfn, entry.section, note, "सभी देशों के लिए पहले से शुल्क-मुक्त।")
    if not entry.sensitive:
        # Agricultural components survive (Article 7(1)); everything else is suspended.
        duty = Duty("0", (Term(Decimal(0)),), flags=mfn.flags)
        note = "Duty-free under GSP with proof of origin."
        return GspRate(GspStatus.DUTY_FREE, duty, entry.section, note, "मूल के प्रमाण के साथ GSP में शुल्क-मुक्त।")
    return GspRate(GspStatus.REDUCED, _reduce(entry, mfn), entry.section, *_reduction_note(entry))


def reduced_rate(entry: GspEntry, rate: Decimal) -> Decimal:
    """The GSP percentage of a sensitive product: Article 7(2) and (3), then the rounding of Article 34."""
    if entry.section in CLOTHING_AND_TEXTILES:
        reduced = rate * Decimal("0.8")
    else:
        reduced = rate - Decimal("3.5")
        if entry.older_share is not None and entry.older_is_sure:
            reduced = min(reduced, rate * entry.older_share)
    return Decimal(0) if reduced <= 1 else reduced.quantize(Decimal("0.1"), ROUND_DOWN)


def _reduce(entry: GspEntry, mfn: Duty) -> Duty:
    """Article 7(2) to (6)."""
    has_percentage = any(t.is_ad_valorem for t in mfn.terms)
    terms: list[Term] = []
    for term in mfn.terms:
        if term.is_ad_valorem:
            terms.append(Term(reduced_rate(entry, term.rate)))
        else:
            terms.append(term if has_percentage else term.scaled(Fraction(7, 10)))
    return Duty(mfn.raw, tuple(terms), maximum=mfn.maximum, flags=mfn.flags)


def _reduction_note(entry: GspEntry) -> tuple[str, str]:
    """The reason for the rate in English and Hindi."""
    if entry.section in CLOTHING_AND_TEXTILES:
        return (
            "GSP gives a 20 % cut in the duty with proof of origin.",
            "मूल के प्रमाण के साथ GSP में शुल्क 20 % कम लगता है।",
        )
    standard = "GSP gives a cut of 3.5 percentage points with proof of origin."
    standard_hi = "मूल के प्रमाण के साथ GSP में शुल्क 3.5 प्रतिशत अंक कम लगता है।"
    if entry.older_share is None:
        return standard, standard_hi
    if entry.older_is_sure:
        return (
            "An older GSP rate is lower and still applies with proof of origin (Article 7(3) of Regulation 978/2012).",
            "GSP की एक पुरानी दर इससे कम है और मूल के प्रमाण के साथ आज भी लागू है (विनियम 978/2012, अनुच्छेद 7(3))।",
        )
    return (
        f"{standard} An older, even lower rate may apply to this code: check TARIC.",
        f"{standard_hi} इस कोड पर एक पुरानी, और भी कम दर लागू हो सकती है: TARIC में जाँचें।",
    )
