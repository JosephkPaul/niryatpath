"""Lower GSP rates that an older scheme set and that still apply today.

Article 7(3) of Regulation (EU) No 978/2012 keeps every older rate that cuts more than 3.5 percentage points. It points
back to Regulations 732/2008, 980/2005 and 2501/2001, and they lead to Regulation 2820/98. That one put products into
groups that pay 85 %, 70 % or 35 % of the normal duty. Shrimp is in the third group, so Indian shrimp pays 4.2 % today
and not 8.5 %.

The lists use the product codes of 1998. The correlation table of the United Nations translates today's codes back.
"""

from __future__ import annotations

import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

#: What each part of Annex I pays, as a share of the normal duty (Article 2 of Regulation 2820/98).
SHARES = {1: Decimal("0.85"), 2: Decimal("0.70"), 3: Decimal("0.35")}

_PAGES = {1: range(15, 29), 2: range(29, 48), 3: range(48, 63)}
#: The code column ends here. Codes that a description mentions lie further to the right.
_CODE_COLUMN_END = 203.0
_ENTRY = re.compile(r"^(ex )?(?:Chapter (\d{2})|(\d{4}(?: \d{2}){0,2}))$")
_SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@dataclass(frozen=True, slots=True)
class OlderEntry:
    """One line of the 1998 lists. ``partial`` marks "ex" codes, where only part of the code is covered."""

    part: int
    code: str
    partial: bool


@dataclass(frozen=True, slots=True)
class OlderShare:
    share: Decimal
    #: False when the old lists put the code into several groups, so that only a customs officer can tell.
    is_sure: bool


def parse_groups(path: Path) -> Iterator[OlderEntry]:
    """Read Parts 1 to 3 of Annex I from the Official Journal."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        for part, pages in _PAGES.items():
            for number in pages:
                page = pdf[number - 1]
                _, height = page.get_size()
                text = page.get_textpage().get_text_bounded(0, 0, _CODE_COLUMN_END, height)
                for line in text.splitlines():
                    if match := _ENTRY.match(line.strip()):
                        yield OlderEntry(part, (match[2] or match[3]).replace(" ", ""), bool(match[1]))
    finally:
        pdf.close()


def read_correlation(path: Path) -> dict[str, frozenset[str]]:
    """Today's six-digit codes and the codes of 1996 that they came from."""
    with zipfile.ZipFile(path) as book:
        shared = [
            "".join(node.text or "" for node in item.iter(f"{_SHEET}t"))
            for item in ElementTree.fromstring(book.read("xl/sharedStrings.xml"))  # noqa: S314 - checksum verified
        ]
        sheet = ElementTree.fromstring(book.read("xl/worksheets/sheet2.xml"))  # noqa: S314
    result: defaultdict[str, set[str]] = defaultdict(set)
    for row in sheet.iter(f"{_SHEET}row"):
        cells = [cell.findtext(f"{_SHEET}v") or "" for cell in row if cell.get("t") == "s"]
        texts = [shared[int(cell)] for cell in cells if cell]
        if len(texts) >= 2 and re.fullmatch(r"\d{6}", texts[0]) and re.fullmatch(r"\d{6}", texts[1]):
            result[texts[0]].add(texts[1])
    return {code: frozenset(old) for code, old in result.items()}


def older_share(
    code: str, correlation: Mapping[str, frozenset[str]], entries: Iterable[OlderEntry]
) -> OlderShare | None:
    """The group of one of today's eight-digit codes, or None when the old lists do not name it."""
    before = correlation.get(code[:6], frozenset({code[:6]}))
    listed = [entry for entry in entries if any(_touches(entry.code, old) for old in before)]
    if before == {code[:6]} and (same := [entry for entry in listed if entry.code == code]):
        listed = same
    else:
        longest = {
            old: max((len(e.code) for e in listed if _touches(e.code, old)), default=0) for old in before
        }
        # A detailed line overrides the heading above it.
        listed = [
            e for e in listed if any(_touches(e.code, old) and len(e.code) == longest[old] for old in before)
        ]
    if not listed:
        return None
    parts = {entry.part for entry in listed}
    is_sure = len(parts) == 1 and not any(entry.partial for entry in listed)
    return OlderShare(min(SHARES[part] for part in parts), is_sure)


def _touches(code: str, hs6: str) -> bool:
    """True when a chapter, heading or line overlaps with a six-digit code."""
    return hs6.startswith(code) or code.startswith(hs6)
