"""Guidance pages of authorities: the main text of a web page, cut at its headings."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from tradecore.documents.markup import Element, parse
from tradecore.documents.reading import Item, MarkupReader
from tradecore.documents.sections import Block, Section

_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4}
_LEFT_OUT = frozenset("nav header footer aside form figure video audio".split())
#: Boxes with a file to download: only its size and language.
_FILES = frozenset({"bcl-file", "ecl-file"})


def read_web_page(path: Path, title: str) -> Iterator[Section]:
    """One section for every heading. The text above the first one is named like the page."""
    root = parse(path.read_text(encoding="utf-8"))
    main = next((element for element in root.elements() if element.tag == "main"), root)
    reader = MarkupReader(skip=_is_left_out, heading=_kind_of_heading, anchor=lambda _: "")
    titles = {1: title}
    blocks: list[Block] = []
    for item in [*reader.read(main), Item("", heading="h1")]:
        if not item.heading:
            blocks.append(Block(item.text, level=item.level, header=item.header))
            continue
        *around, name = titles.values()
        if blocks:
            yield Section(name, " – ".join(around), tuple(blocks), part=name)
        blocks = []
        depth = _HEADINGS[item.heading]
        titles = {above: text for above, text in titles.items() if above < depth} | {depth: item.text}


def _is_left_out(element: Element) -> bool:
    return element.tag in _LEFT_OUT or bool(element.classes & _FILES)


def _kind_of_heading(element: Element) -> str:
    return element.tag if element.tag in _HEADINGS else ""
