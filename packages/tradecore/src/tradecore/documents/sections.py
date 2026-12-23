"""Cuts articles and annexes into passages that can be found, understood and cited alone."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

#: Characters in a passage. With its title and heading it still fits the 512 tokens that a search model reads.
LIMIT = 1200
_LONG_PARAGRAPH = 700
_LONGEST_LEAD = 400
_GAP = "[…]"

_ABBREVIATIONS = (
    "No Nos Art Arts Reg Rs cf vs e.g i.e etc spp sp var Dr Mr Ms St p pp para Para approx Inc Ltd Co"
)
#: A full stop after an abbreviation, or after the number of a paragraph ("3a. The importer"), ends no sentence.
_NOT_AFTER = "".join(rf"(?<!\b{re.escape(word)}\.)" for word in _ABBREVIATIONS.split())
_SENTENCE = re.compile(
    rf"(?<=[.?!]){_NOT_AFTER}(?<!^\d\.)(?<!^\d\d\.)(?<!^\d[a-z]\.)\s+(?=[\"“‘'(\[]?[A-Z0-9(])"
)
_CLAUSE = re.compile(r"(?<=;)\s+")
#: Number of a paragraph or of an item of a list.
_NUMBER = re.compile(r"^(?:\d+[a-z]*\.|\([\w]{1,4}\))\s")
#: A lower-case word, but not the "ex" in front of a product code.
_CONTINUED = re.compile(r"^(?!ex \d)[a-z]")


@dataclass(frozen=True, slots=True)
class Block:
    """A paragraph, an item of a list, a row of a table, or a heading inside an annex."""

    text: str
    page: int | None = None
    #: 0 for a paragraph, 1 for an item of its list, 2 for an item of that item.
    level: int = 0
    is_heading: bool = False
    #: For text in a table: the header, which every passage repeats, and the remarks that the row refers to.
    header: str = ""
    remarks: tuple[str, ...] = ()
    #: The rest of a paragraph that was too long for one passage.
    is_rest: bool = False


@dataclass(frozen=True, slots=True)
class Section:
    """An article or an annex, with the name that people cite."""

    name: str
    title: str
    blocks: tuple[Block, ...]
    #: The chapter or annex that the list of documents refers to, such as "Chapter 3".
    part: str
    anchor: str = ""


@dataclass(frozen=True, slots=True)
class Piece:
    """The part of a section that becomes one passage."""

    heading: str
    text: str
    page: int | None


def cut(section: Section, limit: int = LIMIT) -> Iterator[Piece]:
    """Whole paragraphs where possible. A piece that starts inside a list or a table repeats what introduces it."""
    blocks = [part for block in section.blocks for part in _split_long(block, limit)]
    leads = _leads(blocks)
    start = 0
    for end in _ends(blocks, leads, limit):
        first = start
        while first < end - 1 and blocks[first].is_heading:
            first += 1
        text = leads[first] + _text(blocks[first:end])
        remarks = dict.fromkeys(remark for block in blocks[first:end] for remark in block.remarks)
        yield Piece(
            heading=_heading(section, blocks[: first + 1]),
            text="\n".join([text, *(r for r in remarks if r.removesuffix(f" {_GAP}") not in text)]),
            page=blocks[start].page,
        )
        start = end


def split_sentences(text: str) -> list[str]:
    return _SENTENCE.split(text)


def _split_long(block: Block, limit: int) -> Iterator[Block]:
    """Sentences of a long paragraph, so that it can continue in the next passage. Never less than a clause."""
    if len(block.text) <= _LONG_PARAGRAPH or block.is_heading:
        yield block
        return
    sentences = [
        part
        for sentence in split_sentences(block.text)
        for part in (_CLAUSE.split(sentence) if len(sentence) > limit else [sentence])
    ]
    for number, sentence in enumerate(sentences):
        yield replace(block, text=sentence, is_rest=number > 0)


def _leads(blocks: Sequence[Block]) -> list[str]:
    """What a reader needs first when a passage starts with this block: the words that open the list that it is in,
    and the header of its table."""
    leads: list[str] = []
    openings: list[tuple[Block, str]] = []
    for number, block in enumerate(blocks):
        if block.is_heading:
            openings.clear()
        while openings and openings[-1][0].level >= block.level + _continues(block):
            openings.pop()
        around = [text for opener, text in openings if text and not opener.header]
        row = [text for opener, text in openings if text and opener.header]
        introduction = [*around, *([block.header] if block.header else []), *row]
        is_first = number > 0 and blocks[number - 1].level < block.level
        is_table_row = bool(block.header) and not row
        if block.is_rest or (introduction and not is_first and not is_table_row):
            introduction.append(_GAP)
        leads.append("\n".join(introduction) + (" " if block.is_rest else "\n") if introduction else "")
        openings.append((block, _opening(block.text)))
    return leads


def _opening(text: str) -> str:
    """The sentence that introduces a list, if there is one. The middle of a very long one is left out."""
    sentence = split_sentences(text)[-1]
    if not sentence.endswith(":") or len(sentence) <= _LONGEST_LEAD:
        return sentence if sentence.endswith(":") else ""
    number = _NUMBER.match(text)
    return f"{number[0] if number else ''}{_GAP} {sentence[-_LONGEST_LEAD // 2 :].split(' ', 1)[1]}"


def _continues(block: Block) -> bool:
    """The end of an item that goes on below its own list, such as "if the rate is greater than 0,5"."""
    return block.is_rest or bool(_CONTINUED.match(block.text))


def _ends(blocks: Sequence[Block], leads: Sequence[str], limit: int) -> list[int]:
    """Where to cut. Like a typesetter who breaks lines: fill all passages evenly, and rather begin with a new
    paragraph than in the middle of a list."""
    best: list[tuple[float, int]] = [(0.0, 0)]
    for end in range(1, len(blocks) + 1):
        ends_with_heading = blocks[end - 1].is_heading and end < len(blocks)
        size = 0
        remarks: set[str] = set()
        options: list[tuple[float, int]] = []
        for start in range(end - 1, -1, -1):
            size += len(blocks[start].text) + 1 + sum(map(len, set(blocks[start].remarks) - remarks))
            remarks.update(blocks[start].remarks)
            total = size + len(leads[start])
            if total > limit and options:
                break
            room = max(limit - total, 0) / limit
            options.append((best[start][0] + room**2 + _roughness(blocks[start]), start))
        cost, start = min(options)
        best.append((cost + 5 * ends_with_heading, start))
    ends: list[int] = []
    end = len(blocks)
    while end:
        ends.append(end)
        end = best[end][1]
    return ends[::-1]


def _roughness(first: Block) -> float:
    """How much it disturbs a reader when a passage begins with this block."""
    if first.is_heading:
        return 0.0
    if _continues(first):
        return 0.7
    return 0.1 + 0.25 * first.level


def _heading(section: Section, blocks: Sequence[Block]) -> str:
    """Number and title, and inside an annex also the headings that lead to this place."""
    inner: list[str] = []
    for number in range(len(blocks) - 1, -1, -1):
        if blocks[number].is_heading:
            inner.insert(0, blocks[number].text)
        elif inner:
            break
    title = " – ".join(text for text in (section.title, *inner) if text)
    return f"{section.name}: {title}" if title else section.name


def _text(blocks: Sequence[Block]) -> str:
    text = blocks[0].text
    for block in blocks[1:]:
        text += f" {block.text}" if block.is_rest else f"\n{block.text}"
    return text
