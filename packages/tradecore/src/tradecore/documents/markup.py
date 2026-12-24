"""HTML as a tree of elements, with the parser of the standard library."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

#: Elements that start on a new line.
BLOCKS = frozenset(
    "address article aside blockquote body caption dd div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 "
    "h5 h6 header html li main nav ol p pre section table tbody td tfoot th thead tr ul".split()
)
#: Elements without text for a reader.
INVISIBLE = frozenset("script style noscript template svg head button iframe select".split())
_VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())

#: The text of a link to a footnote.
NOTE_LINK = re.compile(r"^[\s(]*(?:\d{1,3}|\*{1,3}\d*)[\s)]*$")
#: Raised numbers in brackets refer to a remark below a table. Without brackets they can be units, as in "10⁶",
#: which must never become "106".
_REMARK_MARK = re.compile(r"\s*\(\s*([⁰¹²³⁴⁵⁶⁷⁸⁹]+)\s*\)")
_AMENDMENT_MARK = re.compile(r"[►▼](?:[A-Z]{1,2}\d*\b)?|◄")
_RAISED = str.maketrans("0123456789-–+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁻⁺")
_LOWERED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


@dataclass(slots=True)
class Element:
    tag: str
    classes: frozenset[str] = frozenset()
    id: str = ""
    #: Where a link leads to.
    target: str = ""
    #: Rows and columns that a table cell covers.
    rows: int = 1
    columns: int = 1
    is_bold: bool = False
    children: list[Element | str] = field(default_factory=list)

    def elements(self) -> Iterator[Element]:
        """This element and everything in it, in reading order."""
        yield self
        for child in self.children:
            if isinstance(child, Element):
                yield from child.elements()

    def strings(self) -> Iterator[str]:
        for child in self.children:
            if isinstance(child, str):
                yield child
            else:
                yield from child.strings()


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Element("html")
        self._open = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        element = Element(
            tag,
            classes=frozenset(values.get("class", "").split()),
            id=values.get("id", ""),
            target=values.get("href", ""),
            rows=_number(values.get("rowspan")),
            columns=_number(values.get("colspan")),
            is_bold=tag in ("b", "strong") or "font-weight: bold" in values.get("style", ""),
        )
        self._open[-1].children.append(element)
        if tag not in _VOID:
            self._open.append(element)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID:
            self._open.pop()

    def handle_endtag(self, tag: str) -> None:
        """Close the nearest open element of this name. A stray end tag changes nothing."""
        for depth in range(len(self._open) - 1, 0, -1):
            if self._open[depth].tag == tag:
                del self._open[depth:]
                return

    def handle_data(self, data: str) -> None:
        self._open[-1].children.append(data)


def _number(value: str | None) -> int:
    return max(int(value), 1) if value and value.isdigit() else 1


def parse(markup: str) -> Element:
    builder = _TreeBuilder()
    builder.feed(markup)
    builder.close()
    return builder.root


def remove_footnote_marks(root: Element, skip: Callable[[Element], bool]) -> None:
    """Footnotes are left out, so their marks would only disturb. Remarks that are printed below their table stay
    together with their marks: they often decide what a row means."""

    def printed(element: Element) -> Iterator[Element]:
        yield element
        for child in element.children:
            if isinstance(child, Element) and not skip(child):
                yield from printed(child)

    remarks = {f"#{element.id}" for element in printed(root) if element.tag == "a" and element.id}

    def leads_nowhere(child: Element | str) -> bool:
        if isinstance(child, str) or child.tag != "a" or not child.target or child.target in remarks:
            return False
        return bool(NOTE_LINK.match("".join(child.strings())))

    for element in root.elements():
        element.children = [child for child in element.children if not leads_nowhere(child)]


def text_of(element: Element) -> str:
    """Everything in the element on one line."""
    return tidy("".join(words(element)))


def words(element: Element) -> Iterator[str]:
    if element.tag in INVISIBLE:
        return
    is_raised = element.tag == "sup" or bool(element.classes & {"superscript", "oj-super"})
    gap = " " if element.tag in BLOCKS or element.tag == "br" else ""
    yield gap
    for child in element.children:
        if isinstance(child, Element):
            yield from words(child)
        else:
            yield child.translate(_RAISED) if is_raised else child
    yield gap


def tidy(text: str) -> str:
    """Without marks of amendments and needless spaces. Text without any letter or number becomes empty."""
    text = _AMENDMENT_MARK.sub("", text).replace("\u00ad", "")
    text = re.sub(r"—{3,}", "", text)  # stands for words that a later law has deleted
    text = _REMARK_MARK.sub(lambda mark: f" ({mark[1].translate(_LOWERED)})", text)
    text = re.sub(r"\s*\(\s*\)", "", text)  # the brackets around the link to a footnote
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(?<=\() | (?=[.,;:)])", "", text)
    return "" if re.fullmatch(r"[\s—–_.-]*", text) else text
