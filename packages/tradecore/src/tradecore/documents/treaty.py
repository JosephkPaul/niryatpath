"""Trade agreements and Indian export rules: PDFs with numbered articles, annexes and paragraphs."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from tradecore.documents.pdf import Paragraph, read_paragraphs
from tradecore.documents.sections import Block, Section

_HEADING = re.compile(
    r"^(CHAPTER|ANNEX|APPENDIX|SECTION|SUB-SECTION|ARTICLE|NOTE|RULE) (\d[\w.-]*|[A-Z])$", re.IGNORECASE
)
_HANDBOOK_HEADING = re.compile(r"^(\d\.\d{2,3}(?: ?[A-Z]\b)?) (\S.*)$")
#: "(a)Imports" and "exports.However": the handbook often leaves out the space.
_MISSING_SPACE = re.compile(r"(?<=^\([a-z]\))(?=\w)|(?<=[a-z]{2}[.;])(?=[A-Z][a-z])")
#: Depth of one step of a list in points.
_STEP = 28.0


def read_treaty(path: Path, pages: Iterable[int]) -> Iterator[Section]:
    """One section for every article. Annexes without articles are cut at their sections and notes."""
    paragraphs = read_paragraphs(path, pages)
    usual_case = _UsualCase(paragraph.text for paragraph in paragraphs)
    place = _Place()
    for kind, number, title, body in _split_at_headings(paragraphs):
        place = place.enter(kind, number, usual_case(title))
        if body:
            yield Section(place.name, place.title, _blocks(body), part=place.part)


def read_handbook(path: Path, pages: Iterable[int]) -> Iterator[Section]:
    """India's Handbook of Procedures: bold headings such as "2.90 Certificates of Origin (CoO)"."""
    name = title = ""
    body: list[Paragraph] = []
    for paragraph in read_paragraphs(path, pages):
        paragraph.text = _MISSING_SPACE.sub(" ", paragraph.text)
        is_heading = paragraph.is_bold and not paragraph.is_row
        heading = _HANDBOOK_HEADING.match(paragraph.text) if is_heading else None
        if not heading and not (is_heading and paragraph.text.isupper()):
            body.append(paragraph)
            continue
        if name and body:
            yield Section(name, title, _blocks(body), part="Paragraphs")
        name, title = (f"Paragraph {heading[1]}", heading[2]) if heading else ("", "")
        body = []
    if name and body:
        yield Section(name, title, _blocks(body), part="Paragraphs")


@dataclass(frozen=True, slots=True)
class _Place:
    """An article or a part of an annex, named as people cite it."""

    name: str = ""
    title: str = ""
    #: The chapter, annex or appendix around it.
    part: str = ""
    part_title: str = ""

    def enter(self, kind: str, number: str, title: str) -> _Place:
        if kind in ("Chapter", "Annex", "Appendix"):
            part = f"{kind} {number}"
            return _Place(part, title, part, title)
        if kind == "Article":
            around = f" ({self.part}: {self.part_title})" if self.part.startswith("Annex") else ""
            return replace(self, name=f"Article {number}", title=title + around)
        if self.part.startswith("Chapter"):  # its sections only group the articles
            return replace(self, name=self.part, title=self.part_title)
        around = self.name.split(", Sub-section")[0] if kind == "Sub-section" else self.part
        return replace(self, name=f"{around}, {kind} {number}", title=title or self.part_title)


def _split_at_headings(paragraphs: Iterable[Paragraph]) -> Iterator[tuple[str, str, str, list[Paragraph]]]:
    """Kind, number and title of every heading, with the paragraphs below it."""
    kind = number = title = ""
    body: list[Paragraph] = []
    for paragraph in paragraphs:
        if heading := None if paragraph.is_row else _HEADING.match(paragraph.text):
            if kind:
                yield kind, number, title, body
            kind, number, title, body = heading[1].capitalize(), heading[2], "", []
        elif not body and _is_title(paragraph, kind, title):
            title = f"{title} {paragraph.text}".strip()
        else:
            body.append(paragraph)
    if kind:
        yield kind, number, title, body


def _is_title(paragraph: Paragraph, kind: str, begun: str) -> bool:
    """An article always has a title. Other headings have one if the next line is centred. A title in capitals can
    be spread over several paragraphs."""
    if paragraph.is_item or paragraph.is_row:
        return False
    if begun:
        return begun.isupper() and paragraph.text.isupper()
    return kind == "Article" or paragraph.indent > 10


def _blocks(paragraphs: Iterable[Paragraph]) -> tuple[Block, ...]:
    blocks: list[Block] = []
    header: list[str] = []
    is_header = False
    for paragraph in paragraphs:
        if not (paragraph.is_row or paragraph.is_note):  # a footnote stands in the middle of its table
            header = []
        elif paragraph.text in header:  # printed again at the top of the next page
            continue
        is_header = _is_header(paragraph, header, follows_header=is_header)
        if is_header:
            header.append(paragraph.text)
        names = "\n".join(header) if paragraph.is_row and not is_header else ""
        blocks.append(Block(paragraph.text, paragraph.page, _level(paragraph), header=names))
    return tuple(blocks)


def _is_header(paragraph: Paragraph, header: Sequence[str], *, follows_header: bool) -> bool:
    """The first row, and the second if the first is only a title. Forms with numbered fields have no header."""
    if not paragraph.is_row or paragraph.is_item:
        return False
    return not header or (follows_header and " | " not in header[-1])


def _level(paragraph: Paragraph) -> int:
    is_centred = paragraph.indent > 3 * _STEP and not paragraph.is_item
    if paragraph.is_row or is_centred:
        return 0
    is_below = paragraph.is_item and not re.match(r"\(?\d", paragraph.text)
    return round(paragraph.indent / _STEP) + is_below


class _UsualCase:
    """Titles in capitals are hard to read. Write every word as the document mostly writes it in its sentences."""

    def __init__(self, texts: Iterable[str]) -> None:
        self._spellings: dict[str, Counter[str]] = {}
        for text in texts:
            if text.isupper():
                continue
            for word in re.findall(r"(?<=[a-z,] )[\w&-]+", text):
                self._spellings.setdefault(word.lower(), Counter())[word] += 1

    def __call__(self, title: str) -> str:
        if not title.isupper():
            return title
        words = re.sub(r"[\w&-]+", self._usual, title)
        return words[:1].upper() + words[1:]

    def _usual(self, match: re.Match[str]) -> str:
        spellings = self._spellings.get(match[0].lower())
        return spellings.most_common(1)[0][0] if spellings else match[0].lower()
