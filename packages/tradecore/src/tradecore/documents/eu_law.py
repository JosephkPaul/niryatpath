"""EU laws from the EU Publications Office: the current consolidated texts and the original texts, as HTML."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType

from tradecore.documents.markup import Element, parse, remove_footnote_marks, text_of
from tradecore.documents.reading import Item, MarkupReader, in_one_line
from tradecore.documents.sections import Block, Section, split_sentences
from tradecore.documents.tables import is_bold
from tradecore.library import Part

_HEADINGS = {
    "title-article-norm": "article",
    "oj-ti-art": "article",
    "stitle-article-norm": "article title",
    "oj-sti-art": "article title",
    "title-division-1": "chapter",
    "title-division-2": "chapter",
    "oj-ti-section-1": "chapter",
    "oj-ti-section-2": "chapter",
    "title-annex-1": "annex",
    "title-annex-2": "annex",
    "oj-doc-ti": "annex",
    "title-table": "inside",
    "oj-ti-tbl": "inside",
    "oj-ti-grseq-1": "inside",
    **{f"title-gr-seq-level-{level}": "inside" for level in range(1, 10)},
}
#: The heading of the first chapter stands in front of the first article.
_CHAPTERS = ("title-division-1", "oj-ti-section-1")
_LEFT_OUT = frozenset(
    "modref arrow footnote oj-note oj-final oj-signatory toc-1 toc-2 toc-item title-toc".split()
)
_FIRST_ARTICLE = re.compile(r'<p[^>]*class="(?:title-article-norm|oj-ti-art)"|<div[^>]*id="art_')
_FIRST_ANNEX = re.compile(r'<div[^>]*id="anx_|<p[^>]*class="title-annex-1"')
_ANNEX = re.compile(r'<div[^>]*id="anx_')
_ANNEX_NAME = re.compile(r'(?s)<p[^>]*class="(?:title-annex-1|oj-doc-ti)"[^>]*>(.*?)</p>')
_INNER_HEADING = (
    r'<p[^>]*class="title-gr-seq-level-\d"[^>]*>\s*(?:<span[^>]*>\s*)?{text}\s*(?:</span>\s*)?</p>'
)
#: "43. Azocolourants". The number can stand alone on the first line.
_ENTRY = re.compile(r"^(\d{1,3}[a-z]?)\.\s*(\S.*)")
_CHAPTER_NUMBER = re.compile(r"^(?:TITLE|CHAPTER|SECTION|Section|Chapter) [\dIVXLA-Z]+$")
_REMARK = re.compile(r"^\((\d{1,2})\)\s")
#: With a space in front. "Article 3(1)" is no remark.
_CITED_REMARK = re.compile(r"(?<=\s)\((\d{1,2})\)")
_LONGEST_REMARK = 200
_LONGEST_TITLE = 100
_LIST_ITEM = re.compile(r"^(?:\([a-z]{1,4}\)|[–—])\s")


def read_eu_law(path: Path, parts: Sequence[Part]) -> Iterator[Section]:
    """The articles, and the annexes that the list of documents names."""
    markup = path.read_text(encoding="utf-8")
    if any(part.name.startswith("Article") for part in parts):
        yield from _articles(_article_markup(markup))
    for part in parts:
        if part.name.startswith("Annex"):
            yield from _annex(_annex_markup(markup, part), part)


def _parse(markup: str) -> Element:
    tree = parse(markup)
    remove_footnote_marks(tree, skip=_is_left_out)
    return tree


def _is_left_out(element: Element) -> bool:
    return bool(element.classes & _LEFT_OUT)


def _reader(shared_columns: Sequence[str] = ()) -> MarkupReader:
    return MarkupReader(
        skip=_is_left_out,
        heading=_kind_of_heading,
        anchor=lambda element: element.id if re.fullmatch(r"(?:art|anx)_[^.]+", element.id) else "",
        shared_columns=shared_columns,
    )


def _kind_of_heading(element: Element) -> str:
    if "eli-title" in element.classes and element.id.startswith("art_"):
        return "article title"
    if kind := next((_HEADINGS[name] for name in element.classes if name in _HEADINGS), ""):
        return kind
    # Some headings in annexes are only bold: "Iron and steel" in the list of goods for CBAM.
    is_title = element.tag == "p" and is_bold(element) and len(text_of(element)) <= _LONGEST_TITLE
    return "inside" if is_title else ""


def _article_markup(markup: str) -> str:
    """Laws have up to 20 MB of annexes, so cut out what is needed before parsing."""
    first = _FIRST_ARTICLE.search(markup)
    if first is None:
        raise ValueError("This law has no articles that we can recognise.")
    chapter = max(markup.rfind(f'class="{name}"', 0, first.start()) for name in _CHAPTERS)
    start = markup.rfind("<", 0, chapter) if chapter >= 0 else first.start()
    annex = _FIRST_ANNEX.search(markup, first.start())
    return markup[start : annex.start() if annex else len(markup)]


def _annex_markup(markup: str, part: Part) -> str:
    starts = [match.start() for match in _ANNEX.finditer(markup)]
    wanted = part.name.split(",")[0]
    for start, end in zip(starts, [*starts[1:], len(markup)], strict=True):
        name = _ANNEX_NAME.search(markup, start, end)
        if name and _annex_name(text_of(_parse(name[1]))) == wanted:
            return _between(markup[start:end], part)
    raise ValueError(f"This law has no {wanted}.")


def _between(markup: str, part: Part) -> str:
    """The part of an annex between two of its headings. The opening tag stays, because it has the id for links."""
    if part.after:
        markup = markup[: markup.index(">") + 1] + markup[_find_heading(markup, part.after)[1] :]
    if part.before:
        markup = markup[: _find_heading(markup, part.before)[0]]
    return markup


def _find_heading(markup: str, text: str) -> tuple[int, int]:
    match = re.search(_INNER_HEADING.format(text=re.escape(text)), markup)
    if match is None:
        raise ValueError(f"There is no heading {text!r}.")
    return match.span()


def _annex_name(text: str) -> str:
    return re.sub(r"^ANNEX\b", "Annex", text)


def _articles(markup: str) -> Iterator[Section]:
    """Laws without titles for their articles have titles for their chapters, which say at least the subject."""
    name = title = chapter = anchor = ""
    blocks: list[Block] = []
    for item in [*_reader().read(_parse(markup)), Item("", heading="end")]:
        if item.heading in ("article", "chapter", "end"):
            if name and blocks:
                yield Section(name, title or chapter, tuple(blocks), part="Articles", anchor=anchor)
            blocks = []
            name = title = anchor = ""
        if item.heading == "article":
            name, anchor = item.text, item.anchor
        elif item.heading == "chapter":
            chapter = "" if _CHAPTER_NUMBER.match(item.text) else item.text
        elif item.heading == "article title":
            title = f"{title} {item.text}".strip()
        elif name:
            blocks.append(_block(item))


def _annex(markup: str, part: Part) -> Iterator[Section]:
    tree = _parse(markup)
    if part.has_entries:
        yield from _entries(tree, part)
        return
    items = _reader(part.shared_columns).read(tree)
    anchor = next((item.anchor for item in items if item.anchor), "")
    titles = [item.text for item in items if item.heading == "annex"]
    if part.rows:
        items = _only_rows(items, part.rows)
    remarks = {found[1]: _start_of(item.text) for item in items if (found := _REMARK.match(item.text))}
    blocks = [_block(item, remarks) for item in items if item.heading != "annex"]
    yield Section(part.name, " ".join(titles[1:]), tuple(blocks), part=part.name, anchor=anchor)


def _only_rows(items: Sequence[Item], words: str) -> list[Item]:
    """The rows of a table that contain these words, with its header and the remarks below it that they refer to."""
    kept: list[Item] = []
    header: list[Item] = []
    is_wanted = True
    row: Item | None = None
    for item in items:
        remark = _REMARK.match(item.text) if row else None
        if item.is_header:
            header = [*(header if row and row.is_header else []), item]
            row, is_wanted = item, False
        elif item.is_row:
            row, is_wanted = item, words in item.text
            if is_wanted:
                kept += header
                header = []
        elif remark:
            is_wanted = any(f"({remark[1]})" in other.text for other in kept if other.is_row)
        elif row and item.level <= row.level:
            is_wanted = False
        if is_wanted:
            kept.append(item)
    return kept


def _entries(tree: Element, part: Part) -> Iterator[Section]:
    """An annex that is one long table with numbered rows, such as the restrictions in REACH Annex XVII."""
    anchor = next((e.id for e in tree.elements() if e.id.startswith("anx_")), "")
    for row in tree.elements():
        cells = (
            [c for c in row.children if isinstance(c, Element) and c.tag == "td"] if row.tag == "tr" else []
        )
        if len(cells) != 2:
            continue
        subject = "\n".join(item.text for item in _reader().read(cells[0]))
        entry = _ENTRY.match(subject)
        rules = _reader().read(cells[1])
        if entry is None or not rules:
            continue
        details = in_one_line(subject[entry.end() :].splitlines()[1:])
        blocks = [Block(details)] if details else []
        blocks += [_block(item) for item in rules]
        yield Section(
            f"{part.name}, entry {entry[1]}", entry[2], tuple(blocks), part=part.name, anchor=anchor
        )


def _block(item: Item, remarks: Mapping[str, str] = MappingProxyType({})) -> Block:
    level = item.level or int(bool(_LIST_ITEM.match(item.text)))
    cited = _CITED_REMARK.findall(item.text) if item.is_row or item.is_header else ()
    return Block(
        item.text,
        level=0 if item.heading else level,
        is_heading=bool(item.heading),
        header=item.header,
        remarks=tuple(remarks[number] for number in dict.fromkeys(cited) if number in remarks),
    )


def _start_of(remark: str) -> str:
    """The first sentence, or as much of it as helps to understand a table row."""
    sentence = split_sentences(remark)[0]
    return (
        sentence
        if len(sentence) <= _LONGEST_REMARK
        else f"{sentence[:_LONGEST_REMARK].rsplit(' ', 1)[0]} […]"
    )
