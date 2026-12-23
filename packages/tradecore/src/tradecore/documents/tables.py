"""Tables in HTML: which cells belong together and which rows are the header, so that each row can be read alone."""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Sequence

from tradecore.documents.markup import NOTE_LINK, Element, text_of, words

#: "(a)", "1.", "2.1.", "—" and similar in the first column of a list that is set as a table.
MARKER = re.compile(r"^(?:\(?\w{1,6}[).]|\d{1,3}(?:\.\d{1,2})*\.?|[–—•-])$")
_LONGEST_REPEATED = 200

#: The own cells of a row, without the cells of earlier rows that reach down into it.
Cells = Sequence[Element]


def rows_of(table: Element) -> list[Cells]:
    """The rows of this table. A table inside a cell belongs to that cell."""
    rows: list[Cells] = []

    def visit(element: Element) -> None:
        for child in element.children:
            if isinstance(child, Element) and child.tag == "tr":
                rows.append([c for c in child.children if isinstance(c, Element) and c.tag in ("td", "th")])
            elif isinstance(child, Element) and child.tag in ("tbody", "thead", "tfoot"):
                visit(child)

    visit(table)
    return rows


def is_list(rows: Sequence[Cells]) -> bool:
    """Many lists are set as a table with the numbers in the first column."""
    return bool(rows) and all(len(cells) == 2 and _is_marker(cells[0]) for cells in rows)


def _is_marker(cell: Element) -> bool:
    return bool(MARKER.match(marker_of(cell))) or any("dlist-term" in e.classes for e in cell.elements())


def marker_of(element: Element) -> str:
    """The number or the dash in front of an item. A dash alone does not count as text elsewhere."""
    return text_of(element) or ("—" if re.search(r"[–—•-]", "".join(words(element))) else "")


def fill_in[Text](
    rows: Sequence[Cells], read: Callable[[Element], list[Text]]
) -> list[dict[int, list[Text]]]:
    """The paragraphs of every cell by column. The text of a cell that covers several rows is written into each of
    them. Long remarks stand in the first row only."""
    filled: list[dict[int, list[Text]]] = []
    covered: dict[int, tuple[int, list[Text]]] = {}
    for own_cells in rows:
        row: dict[int, list[Text]] = {}
        cells = iter(own_cells)
        column = 0
        while True:
            if column in covered:
                rows_left, row[column] = covered.pop(column)
                if rows_left > 1:
                    covered[column] = rows_left - 1, row[column]
                column += 1
            elif cell := next(cells, None):
                row[column] = read(cell)
                if cell.rows > 1:
                    is_short = len(text_of(cell)) <= _LONGEST_REPEATED
                    covered[column] = cell.rows - 1, row[column] if is_short else []
                column += cell.columns
            elif any(position > column for position in covered):
                column += 1
            else:
                break
        filled.append(row)
    used = {column for row in filled for column, text in row.items() if text}
    return [{column: text for column, text in row.items() if column in used} for row in filled]


def share_values[Text](
    rows: Sequence[Cells], filled: Sequence[dict[int, list[Text]]], names: Sequence[str]
) -> None:
    """Some tables print a value only once and leave the cells of the other rows that share it empty. Write it into
    all these rows. A name stands in the first of its rows. Other values stand in the middle, in a row without a name.
    If empty cells could belong to two values, they stay empty."""
    column = 0
    for title in rows[0] if names else ():
        if text_of(title).startswith(tuple(names)):
            values = [number for number, row in enumerate(filled) if row.get(column)]
            for above, below in itertools.pairwise([*values, len(rows)]):
                belongs_above = column == 0 or not text_of(rows[above][0])
                belongs_below = below < len(rows) and not text_of(rows[below][0])
                if belongs_above != belongs_below:
                    value = filled[above if belongs_above else below][column]
                    for row in filled[above + 1 : below]:
                        row.update({column: value} if column in row else {})
        column += title.columns


def header_rows(rows: Sequence[Cells]) -> frozenset[int]:
    """Numbers of the rows with the names of the columns. At the top of a table some marked or bold cells are enough,
    further down all cells of a new header are marked."""
    found: set[int] = set()
    is_top = True
    for number, own_cells in enumerate(rows):
        cells = [cell for cell in own_cells if text_of(cell)]
        if not cells:
            continue
        is_marked = any(map(_is_marked, cells))
        bold = sum(_is_marked(cell) or is_bold(cell) for cell in cells)
        if is_top:
            is_header = is_marked or bold > len(cells) / 2 or (not found and _has_names_only(own_cells))
        else:
            is_header = is_marked and bold == len(cells)
        if is_header:
            found.add(number)
        else:
            is_top = False
    return frozenset() if is_top else frozenset(found)


def _is_marked(cell: Element) -> bool:
    return cell.tag == "th" or any(e.classes & {"hd-column", "oj-tbl-hdr"} for e in cell.elements())


def is_bold(element: Element) -> bool:
    """Whether all of its text is bold, apart from the marks of footnotes."""

    def has_plain_text(element: Element) -> bool:
        if element.is_bold or element.classes & {"boldface", "oj-bold"}:
            return False
        if element.tag == "a" and NOTE_LINK.match("".join(element.strings())):
            return False
        return any(
            has_plain_text(child) if isinstance(child, Element) else bool(child.strip())
            for child in element.children
        )

    return not has_plain_text(element)


def _has_names_only(cells: Cells) -> bool:
    """Some tables do not mark their header. Names of columns are short and have no numbers."""
    texts = [re.sub(r"\(\d+\)", "", text_of(cell)) for cell in cells]
    return len(texts) > 2 and all(0 < len(text) < 100 and not re.search(r"\d", text) for text in texts)
