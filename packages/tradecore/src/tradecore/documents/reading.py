"""Turns HTML into paragraphs, list items, table rows and headings in reading order."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from tradecore.documents.markup import BLOCKS, INVISIBLE, Element, text_of, tidy, words
from tradecore.documents.tables import (
    MARKER,
    Cells,
    fill_in,
    header_rows,
    is_list,
    marker_of,
    rows_of,
    share_values,
)

_LINE_BREAK = "\u2028"
_EMPTY_CELL = "–"
#: A long table row, or one with a list in a cell, is written as a list, so that it can be read and cut.
_LONG_ROW = 700
_ROW_WITH_LIST = 300
#: Longer names of columns are shortened where the header is repeated.
_LONGEST_NAME = 80


@dataclass(frozen=True, slots=True)
class Item:
    """A piece of text. The cells of a table row are separated by " | "."""

    text: str
    #: Kind of heading, or empty for normal text.
    heading: str = ""
    #: Depth in lists.
    level: int = 0
    #: Id of the article, annex or heading around it.
    anchor: str = ""
    is_header: bool = False
    is_row: bool = False
    #: For text in a table: its header, and the rows that it belongs to by its number, as "3.2.17.3" to "3.2.17".
    header: str = ""


class MarkupReader:
    """Walks through the elements. The rules say what to leave out and what is a heading.

    ``shared_columns`` are the names of table columns in which a value is printed once for several rows.
    """

    def __init__(
        self,
        *,
        skip: Callable[[Element], bool],
        heading: Callable[[Element], str],
        anchor: Callable[[Element], str],
        shared_columns: Sequence[str] = (),
    ) -> None:
        self._skip = skip
        self._heading = heading
        self._anchor = anchor
        self._shared_columns = shared_columns
        self._items: list[Item] = []
        self._text: list[str] = []
        self._marker = ""

    def read(self, element: Element) -> list[Item]:
        self._items, self._text, self._marker = [], [], ""
        self._walk(element, level=0, anchor="")
        self._end_paragraph(level=0, anchor="")
        return self._items

    def _walk(self, element: Element, level: int, anchor: str) -> None:
        for child in element.children:
            if isinstance(child, str):
                self._text.append(child)
            elif child.tag == "br":
                self._text.append(_LINE_BREAK)
            elif child.tag in INVISIBLE or self._skip(child):
                continue
            elif kind := self._heading(child):
                self._end_paragraph(level, anchor)
                if text := text_of(child):
                    self._items.append(Item(text, heading=kind, anchor=self._anchor(child) or anchor))
            elif child.tag == "table":
                self._end_paragraph(level, anchor)
                self._table(rows_of(child), level, anchor)
            elif "grid-list" in child.classes:
                self._end_paragraph(level, anchor)
                marker, *content = [c for c in child.children if isinstance(c, Element)]
                self._list_item(marker, content, level, anchor)
            elif "no-parag" in child.classes:
                self._end_paragraph(level, anchor)
                self._marker = f"{self._marker} {text_of(child)}".strip()
            elif child.tag in BLOCKS and "inline-element" not in child.classes:
                self._end_paragraph(level, anchor)
                inner_level, inner_anchor = level + (child.tag == "li"), self._anchor(child) or anchor
                self._walk(child, inner_level, inner_anchor)
                self._end_paragraph(inner_level, inner_anchor)
            elif any(e.tag in BLOCKS or e.tag == "br" for e in child.elements()):
                self._walk(child, level, anchor)
            else:
                self._text.extend(words(child))

    def _end_paragraph(self, level: int, anchor: str) -> None:
        lines: list[str] = []
        for line in map(tidy, "".join(self._text).split(_LINE_BREAK)):
            if lines and line.startswith("(") and not MARKER.match(line.split()[0]):
                lines[-1] += f" {line}"  # a remark about the line above
            elif line:
                lines.append(line)
        self._text.clear()
        if lines and self._marker:
            lines[0], self._marker = f"{self._marker} {lines[0]}", ""
        self._items += [Item(line, level=level, anchor=anchor) for line in lines]

    def _list_item(self, marker: Element, content: Sequence[Element], level: int, anchor: str) -> None:
        self._marker = f"{self._marker} {marker_of(marker)}".strip()
        for element in content:
            self._walk(element, level + 1, anchor)
            self._end_paragraph(level + 1, anchor)
        self._marker = ""

    def _table(self, rows: Sequence[Cells], level: int, anchor: str) -> None:
        if is_list(rows):
            for marker, content in rows:
                self._list_item(marker, [content], level, anchor)
            return
        cell_reader = MarkupReader(skip=self._skip, heading=lambda _: "", anchor=self._anchor)
        filled = fill_in(rows, cell_reader.read)
        share_values(rows, filled, self._shared_columns)
        headers = header_rows(rows)
        header: list[str] = []
        numbered: dict[str, str] = {}
        for number, cells in enumerate(filled):
            texts = {column: in_one_line(item.text for item in items) for column, items in cells.items()}
            line, short_line = _line(texts), _line({column: _shorten(text) for column, text in texts.items()})
            if number in headers:
                header = [*(header if number - 1 in headers else []), short_line]
                self._items.append(Item(line, level=level, anchor=anchor, is_header=True))
            elif line:
                above = [numbered[row] for row in _numbers_above(texts.get(0, "")) if row in numbered]
                numbered[texts.get(0, "")] = short_line
                row = Item(line, level=level, anchor=anchor, is_row=True, header="\n".join([*header, *above]))
                self._items += _as_list(row, cells, texts) if _is_long(line, cells) else [row]


def in_one_line(paragraphs: Iterable[str]) -> str:
    """ "ex 2106 90 92; ex 2106 90 98", but "Rice (Food)"."""
    line = ""
    for paragraph in paragraphs:
        needs_mark = line and line[-1] not in ".,;:" and not paragraph.startswith("(")
        line += ("; " if needs_mark else " " if line else "") + paragraph
    return line


def _numbers_above(number: str) -> list[str]:
    """The numbers "3", "3.2" and "3.2.17" for "3.2.17.3"."""
    parts = number.split(".")
    return [".".join(parts[:end]) for end in range(1, len(parts))]


def _line(texts: Mapping[int, str]) -> str:
    """Empty cells are marked, so that a value is not taken for one of another column."""
    cells = [text or _EMPTY_CELL for text in texts.values()]
    while cells and cells[-1] == _EMPTY_CELL:
        cells.pop()
    return " | ".join(cells)


def _shorten(name: str) -> str:
    return name if len(name) <= _LONGEST_NAME else f"{name[:_LONGEST_NAME].rsplit(' ', 1)[0]} […]"


def _is_long(line: str, cells: Mapping[int, Sequence[Item]]) -> bool:
    has_list = any(len(items) > 3 for items in cells.values())
    return len(line) > (_ROW_WITH_LIST if has_list else _LONG_ROW)


def _as_list(row: Item, cells: Mapping[int, Sequence[Item]], texts: Mapping[int, str]) -> list[Item]:
    """The short cells, and below them the paragraphs of the longest cell."""
    longest = max(texts, key=lambda column: len(texts[column]))
    rest = _line({column: "…" if column == longest else text for column, text in texts.items()})
    paragraphs = [
        replace(item, level=row.level + 1 + item.level, anchor=row.anchor, header=row.header)
        for item in cells[longest]
    ]
    return paragraphs if rest == "…" else [replace(row, text=f"{rest}:"), *paragraphs]
