"""Parsers for the two tariff schedules in Annex 2-A of the India-EU Free Trade Agreement.

* Appendix 2-A-1: what the EU charges on goods originating in India (Combined Nomenclature, 8 digits).
* Appendix 2-A-2: what India charges on goods originating in the EU (ITC-HS, 8 digits).
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from tradecore.grid import GridRow, iter_rows

_CN8 = re.compile(r"^\d{4} \d{2} \d{2}$")
_ANY_CODE = re.compile(r"^\d{4}(?: \d{1,2}){0,2}$")
_ITCHS = re.compile(r"^\d{8}$")
_DASHES = re.compile(r"^(-(?:\s?-)*)\s*")


@dataclass(frozen=True, slots=True)
class ScheduleLine:
    """A single 8-digit tariff line with its treaty commitment."""

    side: str
    code: str
    chapter: str
    heading: str
    hs6: str
    description: str
    full_description: str
    base_rate: str
    staging: str
    source_doc: str
    source_page: int
    #: India splits some codes by condition ("Completely Built Unit", "Knocked Down"); each gets a number.
    variant: int = 1

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _split_dashes(text: str) -> tuple[int, str]:
    """Return (indent depth, text). The nomenclature encodes hierarchy as leading dashes."""
    match = _DASHES.match(text)
    if not match:
        return 0, text
    return match.group(1).count("-"), text[match.end() :].strip()


def _breadcrumb(stack: list[tuple[int, str]]) -> str:
    """Join the ancestors, skipping bare "Other" links that carry no meaning on their own."""
    parts = [text for _, text in stack]
    useful = [p for i, p in enumerate(parts) if i == len(parts) - 1 or p.lower() != "other"]
    return " > ".join(useful)


def normalise_staging(raw: str) -> str:
    """Repair spacing introduced by wrapped cells so that categories compare equal."""
    text = re.sub(r"\s+", " ", raw).strip()
    text = re.sub(r"-\s+(?=[A-Z])", "-", text)
    return re.sub(r"\s*%", " %", text)


def parse_eu_schedule(sources: Iterable[tuple[Path, int]]) -> Iterator[ScheduleLine]:
    """Parse Appendix 2-A-1. ``sources`` is an ordered list of (pdf, first page of the table).

    The appendix is split over three files, so the description stack is carried across them.
    """
    stack: list[tuple[int, str]] = []
    for path, first_page in sources:
        for row in iter_rows(path, columns=4, first_page=first_page):
            code, text, rate, staging = row.cells
            if code.startswith("CN code") or "SECTION" in text[:9] or text.startswith("CHAPTER"):
                continue
            if not text or (code and not _ANY_CODE.match(code)):
                continue
            depth, label = _split_dashes(text)
            if len(code) == 4:
                depth = 0
            while stack and stack[-1][0] >= depth:
                stack.pop()
            stack.append((depth, label))
            if not _CN8.match(code):
                continue
            digits = code.replace(" ", "")
            yield ScheduleLine(
                side="EU",
                code=digits,
                chapter=digits[:2],
                heading=digits[:4],
                hs6=digits[:6],
                description=label,
                full_description=_breadcrumb(stack),
                base_rate=rate,
                staging=normalise_staging(staging),
                source_doc=path.stem,
                source_page=row.page,
            )


def _is_continuation(row: GridRow) -> bool:
    return not row.cells[0] and bool(row.cells[1]) and not any(row.cells[2:])


def parse_india_schedule(paths: Iterable[Path]) -> Iterator[ScheduleLine]:
    """Parse Appendix 2-A-2 (columns: code, description, unit, BCD, AIDC, cess, SWS, base, staging)."""
    pending: ScheduleLine | None = None
    seen: Counter[str] = Counter()
    for path in paths:
        for row in iter_rows(path, columns=9):
            if pending is not None and _is_continuation(row):
                text = f"{pending.description} {row.cells[1]}"
                pending = ScheduleLine(**{**asdict(pending), "description": text, "full_description": text})
                continue
            code = row.cells[0].replace(" ", "")
            if not _ITCHS.match(code):
                continue
            if pending is not None:
                yield pending
            seen[code] += 1
            pending = ScheduleLine(
                side="IN",
                code=code,
                chapter=code[:2],
                heading=code[:4],
                hs6=code[:6],
                description=row.cells[1],
                full_description=row.cells[1],
                base_rate=row.cells[7],
                staging=normalise_staging(row.cells[8]),
                source_doc=path.stem,
                source_page=row.page,
                variant=seen[code],
            )
    if pending is not None:
        yield pending
