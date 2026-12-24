"""Reads a PDF as paragraphs, list items and table rows.

PDFium gives characters with positions. From these we find the lines, join them to paragraphs also across pages,
drop page numbers and the marks of footnotes, and put every footnote after the paragraph that refers to it.
"""

from __future__ import annotations

import ctypes
import itertools
import re
import statistics
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, NamedTuple

from tradecore.grid import Segment, rulings

#: A list marker: "1.", "(a)", "(iv)" or a dash with a tab behind it, "(a)" right before a capital letter, or "b)".
_MARKER = re.compile(r"^(?:\d{1,2}\.\t|\([a-z]{1,4}\)[\tA-Z]|\(\d{1,2}\)\t|[–—•-]\t|[a-z]\)[\t A-Z])")
_PAGE_NUMBER = re.compile(r"^(?:& /[a-z]{2} )?\d{1,4}$")
_FOOTNOTE = re.compile(r"^\(?\d{1,2}\)?$|^\*{1,3}$")
#: The end of a sentence or of a list item.
_FINISHED = re.compile(r"[.;:!?]$|; (?:and|or)$")
_BLANK_LINE = re.compile(r"^_{4,}$")
_RAISED = str.maketrans("0123456789-+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺")
_LOWERED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
#: A raised number in brackets is the mark of a remark: "3.2(3)" in a form, not a power.
_RAISED_IN_BRACKETS = re.compile(r"\([⁰¹²³⁴⁵⁶⁷⁸⁹]+\)")
_BOLD = 600
_BOTTOM_MARGIN = 60.0
_LINE_END = "\n"


@dataclass(slots=True)
class Paragraph:
    """A paragraph with the page it starts on. The cells of a table row are separated by " | "."""

    text: str
    page: int
    #: Distance from the left margin in points: the depth of a list item, or a centred title.
    indent: float
    is_bold: bool = False
    is_item: bool = False
    is_row: bool = False
    is_note: bool = False
    #: The last line reaches the right margin, so the paragraph may go on after the page break.
    is_open: bool = False


#: The rules above and left of a table cell. Together they name its row and its column.
_Cell = tuple[float, float]


@dataclass(frozen=True, slots=True)
class _Char:
    text: str
    x: float
    y: float
    size: float
    is_tab: bool


@dataclass(slots=True)
class _Line:
    chars: list[_Char]
    is_bold: bool
    #: Number of the footnote that starts with this line.
    note: str = ""
    #: Numbers of footnotes that the line refers to.
    marks: list[str] = field(default_factory=list)
    #: Table cells of its first and of its last character.
    cells: tuple[_Cell | None, _Cell | None] = (None, None)

    @property
    def left(self) -> float:
        return self.chars[0].x

    @property
    def first(self) -> _Char:
        return self.chars[0]

    @property
    def last(self) -> _Char:
        return self.chars[-1]


class _Box(NamedTuple):
    """Borders of a table cell."""

    left: float
    top: float
    bottom: float


@dataclass(slots=True, eq=False)
class _Row:
    """A table row and the borders of its cells."""

    paragraph: Paragraph
    boxes: list[_Box] = field(default_factory=list)
    #: The cells with their own text. Empty if the borders do not fit the text.
    cells: list[tuple[_Box, str]] = field(default_factory=list)
    #: Cells that began in another row and reach into this one: left border and text.
    from_above: list[tuple[float, str]] = field(default_factory=list)

    @property
    def middle(self) -> float:
        return (self.boxes[0].top + self.boxes[0].bottom) / 2

    def has_column(self, left: float) -> bool:
        taken = [*(box.left for box, _ in self.cells), *(left for left, _ in self.from_above)]
        return any(_is_near(left, other) for other in taken)

    def split(self) -> None:
        texts = self.paragraph.text.split(" | ")
        if len(texts) == len(self.boxes):
            self.cells = list(zip(self.boxes, texts, strict=True))

    def write(self) -> None:
        if self.from_above:
            cells = [*((box.left, text) for box, text in self.cells), *self.from_above]
            self.paragraph.text = " | ".join(text for _, text in sorted(cells, key=lambda cell: cell[0]))


def read_paragraphs(path: Path, pages: Iterable[int]) -> list[Paragraph]:
    """All paragraphs of the given pages (counted from 1) in reading order."""
    import pypdfium2 as pdfium

    paragraphs: list[Paragraph] = []
    rows: list[_Row] = []
    pdf = pdfium.PdfDocument(str(path))
    try:
        for number in pages:
            page = pdf[number - 1]
            text_page = page.get_textpage()
            new, rows = _paragraphs(number, _lines(text_page), *rulings(page), rows)
            _append(paragraphs, new)
            text_page.close()
            page.close()
    finally:
        pdf.close()
    return _mend_words(paragraphs)


def _append(paragraphs: list[Paragraph], page: list[Paragraph]) -> None:
    """Join a paragraph that the page break cut in two."""
    previous = next((p for p in reversed(paragraphs) if not p.is_note), None)
    first = next((p for p in page if not p.is_note), None)
    if previous and first and previous.is_open and not (first.is_item or first.is_row or first.is_bold):
        previous.text += _LINE_END + first.text
        previous.is_open = first.is_open
        page = [p for p in page if p is not first]
    paragraphs.extend(page)


def _lines(text_page: Any) -> list[_Line]:
    """Characters by line. A raised number makes PDFium start a new line, so such parts are put together again."""
    import pypdfium2.raw as pdfium

    x, y = ctypes.c_double(), ctypes.c_double()
    lines: list[_Line] = []
    chars: list[_Char] = []
    is_bold = False
    for index in range(text_page.count_chars() + 1):
        code = pdfium.FPDFText_GetUnicode(text_page, index) if index < text_page.count_chars() else 10
        if code == 10:
            while chars and chars[-1].text.isspace():
                chars.pop()
            if chars and lines and _is_same_line(lines[-1].last, chars[0]):
                lines[-1].chars.extend(chars)
            elif chars:
                lines.append(_Line(chars, is_bold))
            chars = []
            continue
        if code == 13 or (not chars and chr(code).isspace()):
            continue
        if code != 32:
            is_bold = pdfium.FPDFText_GetFontWeight(text_page, index) >= _BOLD and (is_bold or not chars)
        pdfium.FPDFText_GetCharOrigin(text_page, index, x, y)
        size = pdfium.FPDFText_GetFontSize(text_page, index)
        is_tab = code == 32 and pdfium.FPDFText_IsGenerated(text_page, index) == 1
        text = "-" if code in (0x02, 0xFFFE) else chr(code)
        chars.append(_Char(text, x.value, y.value, size, is_tab))
    return lines


def _is_same_line(last: _Char, following: _Char) -> bool:
    size = max(last.size, following.size)
    return abs(last.y - following.y) < size / 2 and 0 < following.x - last.x < 3 * size


def _paragraphs(
    page: int,
    lines: list[_Line],
    horizontal: Sequence[Segment],
    vertical: Sequence[Segment],
    rows_before: Sequence[_Row],
) -> tuple[list[Paragraph], list[_Row]]:
    """The paragraphs of a page, and its table rows. A table can go on from the rows of the page before."""
    lines = [line for line in lines if not _is_page_number(line)]
    if not lines:
        return [], []
    vertical = [*vertical, *_missing_rules(horizontal, vertical)]
    for line in lines:
        line.cells = _cell(line.first, horizontal, vertical), _cell(line.last, horizontal, vertical)
    margin = min(line.left for line in lines)
    right = max(line.last.x for line in lines)
    _find_footnotes(lines, margin)
    _join_fractions(lines, horizontal)
    spacing = _usual_spacing(lines)
    paragraphs: list[Paragraph] = []
    cited_in: dict[str, Paragraph] = {}
    notes: list[tuple[str, Paragraph]] = []
    rows: list[_Row] = []
    row: _Cell | None = None
    previous: _Line | None = None
    is_open = False
    for line in lines:
        cell, last_cell = line.cells
        text = _text(line, vertical if cell else ())
        if _BLANK_LINE.match(text):
            previous = None
            continue
        in_note = bool(notes) and paragraphs[-1] is notes[-1][1]
        if previous is None or line.note:
            starts = True
        elif cell or row:
            starts = not (cell and row and _is_near(cell[0], row[0]))
        elif in_note:
            starts = False
        else:
            gap = previous.last.y - line.first.y
            changes_weight = previous.is_bold != line.is_bold
            is_new_item = _is_item(line) and not (is_open and previous.last.x > right - 60)
            starts = gap > 1.35 * spacing or gap < -spacing / 2 or is_new_item or changes_weight
        if starts:
            new = Paragraph(
                text, page, line.left - margin, line.is_bold, _is_item(line), bool(cell), bool(line.note)
            )
            paragraphs.append(new)
            if line.note:
                notes.append((line.note, new))
            elif cell:
                rows.append(_Row(new))
        elif cell and row and not _is_near(cell[1], row[1]):
            paragraphs[-1].text += f" | {text}"
        else:
            paragraphs[-1].text += _LINE_END + text
        if cell and rows and rows[-1].paragraph is paragraphs[-1]:
            _add_boxes(rows[-1].boxes, line, horizontal, vertical)
        is_open = not (cell or _FINISHED.search(text))
        paragraphs[-1].is_open = is_open and line.last.x > right - 90
        cited_in.update(dict.fromkeys(line.marks, paragraphs[-1]))
        row, previous = last_cell or cell, line
    for table_row in rows:
        table_row.split()
    joined = _join_header_levels(rows)
    rows = [table_row for table_row in rows if table_row not in joined]
    paragraphs = [p for p in paragraphs if not any(p is table_row.paragraph for table_row in joined)]
    _repeat_merged_cells(rows)
    _continue_merged_cells(rows_before, rows, horizontal, vertical)
    return _place_notes(paragraphs, notes, cited_in), rows


def _add_boxes(
    boxes: list[_Box], line: _Line, horizontal: Sequence[Segment], vertical: Sequence[Segment]
) -> None:
    for char in line.chars:
        if (cell := _cell(char, horizontal, vertical)) and not (boxes and _is_near(boxes[-1].left, cell[1])):
            bottom = max(
                r.at for r in horizontal if r.at <= char.y and r.start <= char.x + 1 and char.x <= r.end
            )
            boxes.append(_Box(cell[1], cell[0], bottom))


def _join_header_levels(rows: Sequence[_Row]) -> list[_Row]:
    """In a header, "Price below EUR 15,000" can stand over the two columns "Duty" and "Quota". One row names every
    column in full: "Price below EUR 15,000: Duty". Returns the rows of a second level that are now part of the first."""
    joined: list[_Row] = []
    for number, row in enumerate(rows):
        if len(row.cells) < 2 or row in joined:
            continue
        # The first column has one level only, so its cell is as high as the whole header.
        header = row.boxes[0]
        following = rows[number + 1] if number + 1 < len(rows) else row
        second = [cell for cell in following.cells if following is not row]
        if not all(_is_near(box.bottom, header.bottom) for box, _ in second):
            second = []
        cells = [*row.cells, *second]
        upper = sorted(cell for cell in cells if _is_near(cell[0].top, header.top))
        lower = [cell for cell in cells if cell not in upper]
        if not all(_is_near(box.bottom, header.bottom) for box, _ in lower):
            continue
        columns: list[tuple[_Box, str]] = []
        most = 0
        for (box, text), after in itertools.zip_longest(upper, upper[1:]):
            right = after[0].left if after else float("inf")
            below = [
                cell
                for cell in lower
                if _is_near(cell[0].top, box.bottom) and box.left - 3 < cell[0].left < right - 3
            ]
            columns += [(part, f"{text}: {name}") for part, name in below] or [(box, text)]
            most = max(most, len(below))
        if most < 2 or len(columns) != len(lower) + sum(_is_near(b.bottom, header.bottom) for b, _ in upper):
            continue
        row.cells = [(box._replace(top=header.top), text) for box, text in sorted(columns)]
        row.boxes = [box for box, _ in row.cells]
        row.paragraph.text = " | ".join(text for _, text in row.cells)
        if second:
            joined.append(following)
    return joined


def _repeat_merged_cells(rows: Sequence[_Row]) -> None:
    """A cell can reach over several rows, such as "No concession" for all years. Its text stands in one of them only,
    and the numbers of the others would move into the wrong column. So every row with several cells gets it, but no
    long texts."""
    for row in rows:
        if len(row.cells) < 2:
            continue
        for other in rows:
            for box, text in other.cells:
                is_beside = other is not row and box.bottom < row.middle < box.top
                if is_beside and len(text) <= 40 and not row.has_column(box.left):
                    row.from_above.append((box.left, text))
    for row in rows:
        row.write()


def _continue_merged_cells(
    before: Sequence[_Row], rows: Sequence[_Row], horizontal: Sequence[Segment], vertical: Sequence[Segment]
) -> None:
    """A table that goes on after a page break repeats its title, but a cell over several rows is empty there. Its text
    stands on the page before."""
    if not (before and rows) or rows[0].paragraph.text not in [row.paragraph.text for row in before]:
        return
    filled = [box for row in rows for box in row.boxes]
    for left, text in before[-1].from_above:
        top: float | None = None
        for row in rows:
            if len(row.cells) < 2 or row.has_column(left):
                continue
            cell = _cell(_Char("", left + 2, row.middle, 0, is_tab=False), horizontal, vertical)
            if not cell or any(_is_near(b.left, cell[1]) and _is_near(b.top, cell[0]) for b in filled):
                continue
            # Only the first empty cell of the column goes on from the page before.
            top = cell[0] if top is None else top
            if _is_near(cell[1], left) and _is_near(cell[0], top):
                row.from_above.append((left, text))
    for row in rows:
        row.write()


def _missing_rules(horizontal: Sequence[Segment], vertical: Sequence[Segment]) -> Iterator[Segment]:
    """Some tables only have a frame and no rule between two columns. But the rules between their rows are drawn cell
    by cell, so they are interrupted where the next column begins."""
    borders = [rule.at for rule in vertical]
    if any(min(borders) + 3 < border < max(borders) - 3 for border in borders):
        return
    for left in horizontal:
        for right in horizontal:
            if abs(left.at - right.at) > 1 or not 0 < right.start - left.end < 3:
                continue
            if below := [r.at for r in horizontal if r.at < left.at - 3 and r.start <= right.start <= r.end]:
                yield Segment(right.start, max(below), left.at)


def _is_near(rule: float, other: float) -> bool:
    """Every cell has its own borders, so the same line can be drawn a little higher in the next cell."""
    return abs(rule - other) < 3


def _is_page_number(line: _Line) -> bool:
    return line.first.y < _BOTTOM_MARGIN and bool(_PAGE_NUMBER.match("".join(c.text for c in line.chars)))


def _is_item(line: _Line) -> bool:
    """A marker in running text, such as "point (b) of", is followed by a normal space and not by a tab."""
    start = "".join("\t" if char.is_tab else char.text for char in line.chars[:8])
    return bool(_MARKER.match(start))


def _usual_spacing(lines: Sequence[_Line]) -> float:
    """Distance between two lines of a paragraph. Tables and footnotes are set closer."""
    body = [line for line in itertools.takewhile(lambda line: not line.note, lines) if not line.cells[0]]
    gaps = (above.last.y - below.first.y for above, below in itertools.pairwise(body))
    return statistics.median([gap for gap in gaps if 10 <= gap <= 26] or [20.0])


def _find_footnotes(lines: Sequence[_Line], margin: float) -> None:
    """A small number is the mark of a footnote only if a line on the same page starts with the same number."""
    size = statistics.mode(round(char.size, 1) for line in lines for char in line.chars if not char.is_tab)
    runs = [(line, run) for line in lines for run in _small_runs(line, size)]
    starts = {
        run_text: line
        for line, (start, end, run_text) in runs
        if start == 0 and end < len(line.chars) and line.left < margin + 4 and not line.cells[0]
    }
    cited = {run_text for line, (_, _, run_text) in runs if starts.get(run_text, line) is not line}
    for line, (start, end, run_text) in reversed(runs):
        if run_text not in cited:
            continue
        if starts[run_text] is line and start == 0:
            line.note = run_text
        else:
            line.marks.append(run_text)
        del line.chars[start:end]
    for line in lines:
        while line.note and line.chars[0].text.isspace():
            del line.chars[0]


def _small_runs(line: _Line, size: float) -> Iterator[tuple[int, int, str]]:
    """Position and text of small numbers in a line."""
    start = 0
    while start < len(line.chars):
        end = start
        while end < len(line.chars) and not line.chars[end].is_tab and line.chars[end].size < 0.8 * size:
            end += 1
        text = "".join(char.text for char in line.chars[start:end]).strip()
        if _FOOTNOTE.match(text):
            yield start, end, text
        start = end + 1


def _join_fractions(lines: list[_Line], horizontal: Sequence[Segment]) -> None:
    """A formula has a rule between two lines. In running text this becomes "(FOB − VNM) / FOB"."""
    for rule in horizontal:
        for above, below in itertools.pairwise(lines):
            is_near = 0 < above.last.y - below.first.y < 3 * below.first.size
            is_between = above.last.y > rule.at > below.first.y and rule.start - 3 < below.left < rule.end
            in_table = above.cells[0] or below.cells[0]
            if in_table or below.note or above.last.x > rule.end or not (is_near and is_between):
                continue
            top = next(number for number, char in enumerate(above.chars) if char.x > rule.start - 3)
            needs_brackets = any(char.text.isspace() for char in above.chars[top:])
            if needs_brackets:
                above.chars.insert(top, replace(above.chars[top], text="("))
            above.chars += [replace(above.last, text=c) for c in (") / " if needs_brackets else " / ")]
            above.chars += below.chars
            lines.remove(below)
            break


def _text(line: _Line, vertical: Sequence[Segment]) -> str:
    """The text of a line. In a table a vertical rule between two characters separates two cells."""
    parts: list[str] = []
    usual = statistics.mode(round(char.size, 1) for char in line.chars if not char.is_tab)
    base = statistics.mode(round(char.y, 1) for char in line.chars if char.size >= 0.8 * usual)
    for number, char in enumerate(line.chars):
        before = line.chars[number - 1] if number else None
        if before and any(
            min(before.x, char.x) < rule.at <= max(before.x, char.x) and rule.start <= char.y <= rule.end
            for rule in vertical
            if not char.is_tab
        ):
            parts.append(" | ")
        elif before and char.x - before.x > 2 * usual and not (before.text.isspace() or char.text.isspace()):
            parts.append(" ")
        is_raised = char.size < 0.8 * usual and char.y > base + 1
        parts.append(char.text.translate(_RAISED) if is_raised else char.text)
    text = "".join(parts).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    text = _RAISED_IN_BRACKETS.sub(lambda mark: mark[0].translate(_LOWERED), text)
    text = "".join(unicodedata.normalize("NFKC", c) if "\U0001d400" <= c <= "\U0001d7ff" else c for c in text)
    return re.sub(r"\s+", " ", re.sub(r"\s*\|\s*", " | ", text)).strip()


def _cell(char: _Char, horizontal: Sequence[Segment], vertical: Sequence[Segment]) -> _Cell | None:
    above = [r.at for r in horizontal if r.at > char.y and r.start <= char.x + 1 and char.x <= r.end]
    below = [r.at for r in horizontal if r.at <= char.y and r.start <= char.x + 1 and char.x <= r.end]
    left = [r.at for r in vertical if r.at <= char.x + 1 and r.start <= char.y <= r.end]
    return (min(above), max(left)) if above and below and left else None


def _place_notes(
    paragraphs: list[Paragraph], notes: Sequence[tuple[str, Paragraph]], cited_in: dict[str, Paragraph]
) -> list[Paragraph]:
    placed = [p for p in paragraphs if not p.is_note]
    for mark, note in reversed(notes):
        note.text = f"Note: {note.text}"
        position = next((n for n, p in enumerate(placed) if p is cited_in.get(mark)), len(placed) - 1)
        placed.insert(position + 1, note)
    return placed


def _mend_words(paragraphs: list[Paragraph]) -> list[Paragraph]:
    """Join the lines. A narrow table cell can cut a word in two: "Classifica" and "tion" become one word again if
    the document uses that word elsewhere and never its first half."""
    known = Counter(word for p in paragraphs for word in re.findall(r"\w+", p.text.lower()))

    def join(match: re.Match[str]) -> str:
        left, right = match[1], match[2]
        is_cut = known[(left + right).lower()] and known[left.lower()] < 2 and right.islower()
        return left if left.endswith("-") or is_cut else f"{left} "

    for paragraph in paragraphs:
        paragraph.text = re.sub(rf"(\S+){_LINE_END}(?=(\w*))", join, paragraph.text)
    return paragraphs
