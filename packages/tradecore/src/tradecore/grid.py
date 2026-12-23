"""Exact table extraction from ruled PDFs.

The treaty annexes are typeset as ruled tables, so instead of guessing rows from text positions we
read the ruling lines themselves, derive the cell grid, and ask PDFium for the text inside each cell.
Wrapped cells ("TRQ-EU ICE" / "passenger vehicles") therefore come out whole.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_MIN_RULE_LENGTH = 40.0
_MAX_RULE_THICKNESS = 2.5
_MIN_ROW_HEIGHT = 6.0
_MERGE_TOLERANCE = 2.0


@dataclass(frozen=True, slots=True)
class GridRow:
    """One table row: the 1-based page it came from and its cell texts, left to right."""

    page: int
    cells: tuple[str, ...]
    top: float
    bottom: float


@dataclass(frozen=True, slots=True)
class Segment:
    """A ruling line: its position, and where it starts and ends along the other axis."""

    at: float
    start: float
    end: float


def clean_text(text: str) -> str:
    """Collapse whitespace and repair the hyphen PDFium marks when a word wraps between lines."""
    text = text.replace("\ufffe", "-").replace("\x02", "-").replace("\u00ad", "")
    return re.sub(r"\s+", " ", text).strip()


def _merge(values: list[float]) -> list[float]:
    """Merge near-identical coordinates (a border is often drawn as several short segments)."""
    merged: list[float] = []
    for value in sorted(values):
        if not merged or value - merged[-1] > _MERGE_TOLERANCE:
            merged.append(value)
    return merged


def rulings(page: Any) -> tuple[list[Segment], list[Segment]]:
    """Horizontal and vertical ruling lines of a page. PDF coordinates count from the bottom."""
    import pypdfium2.raw as raw

    horizontal: list[Segment] = []
    vertical: list[Segment] = []
    for obj in page.get_objects(max_depth=3):
        if obj.type != raw.FPDF_PAGEOBJ_PATH:
            continue
        left, bottom, right, top = obj.get_bounds()
        if right - left > _MIN_ROW_HEIGHT and top - bottom < _MAX_RULE_THICKNESS:
            horizontal.append(Segment((top + bottom) / 2, left, right))
        elif top - bottom > _MIN_ROW_HEIGHT and right - left < _MAX_RULE_THICKNESS:
            vertical.append(Segment((left + right) / 2, bottom, top))
    return horizontal, vertical


def _rules(page: Any, height: float) -> tuple[list[float], list[float]]:
    horizontal, vertical = rulings(page)
    rows = [height - rule.at for rule in horizontal if rule.end - rule.start > _MIN_RULE_LENGTH]
    return _merge(rows), _merge([rule.at for rule in vertical])


def iter_rows(
    path: Path | str, *, columns: int, first_page: int = 1, last_page: int | None = None
) -> Iterator[GridRow]:
    """Yield every row of every table that has exactly ``columns`` columns."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        end = min(last_page or len(pdf), len(pdf))
        for index in range(first_page - 1, end):
            page = pdf[index]
            _, height = page.get_size()
            ys, xs = _rules(page, height)
            if len(xs) != columns + 1 or len(ys) < 2:
                continue
            text = page.get_textpage()
            for top, bottom in itertools.pairwise(ys):
                if bottom - top < _MIN_ROW_HEIGHT:
                    continue
                cells = tuple(
                    clean_text(text.get_text_bounded(left, height - bottom, right, height - top))
                    for left, right in itertools.pairwise(xs)
                )
                if any(cells):
                    yield GridRow(index + 1, cells, top, bottom)
            text.close()
            page.close()
    finally:
        pdf.close()
