"""The words of a PDF page where the eye sees them.

A PDF stores letters in the order in which a program printed them, often all labels first and then all values. So the
letters are put into rows and cells again by their position, and the rules can ask "what stands right of this label?".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

#: Nobody writes more into one box. A file that does wants to keep the rules busy.
_LONGEST_CELL = 400


@dataclass(frozen=True, slots=True)
class Letter:
    text: str
    left: float
    right: float
    bottom: float
    height: float


@dataclass(frozen=True, slots=True)
class Cell:
    """Words that stand together. ``row`` counts through all pages, ``bottom`` starts anew on each page."""

    text: str
    left: float
    right: float
    bottom: float
    height: float
    page: int
    row: int

    def is_over(self, other: Cell) -> bool:
        """They share a column: both start at the same place, or one stands above or below the other."""
        width = min(self.right, other.right) - max(self.left, other.left)
        return width > 0 or abs(self.left - other.left) < 2 * self.height


def _cells(row: Sequence[Letter]) -> Iterator[list[Letter]]:
    """A gap that is wider than a letter is high separates two cells."""
    cell: list[Letter] = []
    for letter in sorted(row, key=lambda letter: letter.left):
        if cell and letter.left - cell[-1].right > max(letter.height, cell[-1].height):
            yield cell
            cell = []
        cell.append(letter)
    if cell:
        yield cell


def _words(cell: Sequence[Letter]) -> str:
    text = cell[0].text
    for before, letter in pairwise(cell[:_LONGEST_CELL]):
        text += " " * (letter.left - before.right > 0.15 * letter.height) + letter.text
    return text


def _rows(letters: Iterable[Letter]) -> Iterator[list[Letter]]:
    row: list[Letter] = []
    for letter in sorted(letters, key=lambda letter: -letter.bottom):
        if row and row[0].bottom - letter.bottom > 0.5 * min(row[0].height, letter.height):
            yield row
            row = []
        row.append(letter)
    if row:
        yield row


@dataclass
class Sheet:
    """All pages of a document as one long table of cells."""

    rows: list[list[Cell]] = field(default_factory=list)

    def add_page(self, letters: Iterable[Letter]) -> None:
        page = self.rows[-1][0].page + 1 if self.rows else 0
        for row in _rows(letters):
            self.rows.append(
                [
                    Cell(
                        text=_words(cell),
                        left=cell[0].left,
                        right=max(letter.right for letter in cell),
                        bottom=cell[0].bottom,
                        height=max(letter.height for letter in cell),
                        page=page,
                        row=len(self.rows),
                    )
                    for cell in _cells(row)
                ]
            )

    @property
    def text(self) -> str:
        return "\n".join("   ".join(cell.text for cell in row) for row in self.rows)

    def find(self, label: re.Pattern[str]) -> Iterator[tuple[Cell, re.Match[str]]]:
        for row in self.rows:
            for cell in row:
                if match := label.search(cell.text):
                    yield cell, match

    def right_of(self, cell: Cell) -> list[Cell]:
        return [other for other in self.rows[cell.row] if other.left > cell.left]

    def below(self, cell: Cell, most: int, gap: float = 2.5) -> Iterator[Cell]:
        """The cells under this one, until the paper is empty for more than ``gap`` lines."""
        last = cell
        for row in self.rows[cell.row + 1 :]:
            if row[0].page != cell.page or last.bottom - row[0].bottom > gap * last.height or most == 0:
                return
            if under := next((other for other in row if cell.is_over(other)), None):
                yield under
                last = under
                most -= 1
