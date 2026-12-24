"""Compares every passage of the index with its document, read here in a much simpler way than by the readers.

Needs ``tradecore library fetch`` and ``build``; skipped when the documents or the index are absent.
"""

import html
import itertools
import re
from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest
from tradecore.library import (
    Document,
    DocumentPassage,
    load_document_passages,
    load_documents,
    path_of,
    shared_dir,
)

SHARED = shared_dir() or Path("shared")
DOCUMENTS = {document.id: document for document in load_documents()}
PASSAGES: dict[str, list[DocumentPassage]] = defaultdict(list)
for _passage in load_document_passages(SHARED):
    PASSAGES[_passage.document_id].append(_passage)
SEARCHED = [document for document in DOCUMENTS.values() if document.is_searched]
AGREEMENT = [document for document in SEARCHED if document.reader == "treaty"]

pytestmark = [
    pytest.mark.official,
    pytest.mark.skipif(not PASSAGES, reason="official documents not downloaded or not indexed"),
]

#: The heading stands alone on its line: "ARTICLE 3.18", "ANNEX 3-A", "Appendix 3-B-1".
_HEADING = re.compile(
    r"^\s*(article|annex|appendix) (\d+(?:-[A-Z](?:-\d+)?(?:\.\d+)?|\.\d+))\s*$", re.IGNORECASE | re.MULTILINE
)
_LOWERED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
#: Letters that must stand in the document in the same order.
_WINDOW = 24


def _letters(text: str) -> str:
    return "".join(re.findall(r"[a-z0-9]", text.lower().translate(_LOWERED)))


@cache
def _pages(document_id: str) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path_of(DOCUMENTS[document_id], SHARED)))
    return [page.get_textpage().get_text_range().replace("\r", "") for page in pdf]


@cache
def _law(document_id: str) -> dict[str, str]:
    """The letters behind every anchor of a law, and with the key "" those of the whole law."""
    markup = path_of(DOCUMENTS[document_id], SHARED).read_text(encoding="utf-8")
    # "►C1" and "◄" show where a later law has changed something.
    markup = re.sub(r"(?s)<(script|style).*?</\1>|►\s*(?:<[^>]+>)*\s*[A-Z]\d+|◄", " ", markup)
    starts = [
        (found.start(), found[1]) for found in re.finditer(r'(?<=<)[^<>]*\bid="((?:art|anx)_[^".]+)"', markup)
    ]
    parts: dict[str, str] = {}
    for (start, anchor), (end, _) in itertools.pairwise([*starts, (len(markup), "")]):
        parts.setdefault(anchor, markup[start:end])  # a link opens the first place with this name
    return {
        anchor: _letters(html.unescape(re.sub(r"<[^>]*>", "", part)))
        for anchor, part in {**parts, "": markup}.items()
    }


def _source(passage: DocumentPassage) -> str:
    if passage.page is None:
        return _law(passage.document_id)[passage.anchor]
    # A passage can begin with the words that introduce its list on an earlier page, and end on a later one.
    pages = _pages(passage.document_id)[max(passage.page - 4, 0) : passage.page + 3]
    return _letters("".join(pages))


def _share_found(passage: DocumentPassage) -> float:
    source, windows = _source(passage), []
    # In a header with two levels, "Price: Quota" stands on the page as two cells.
    text = "\n".join(row.replace(": ", " | ") if " | " in row else row for row in passage.text.split("\n"))
    for piece in re.split(r"\n| \| |\[…\]", text):
        letters = _letters(piece)
        windows += [letters[n : n + _WINDOW] for n in range(0, max(len(letters) - _WINDOW, 0) + 1, 6)]
    return sum(window in source for window in windows) / len(windows)


def _headings(document: Document) -> Iterator[tuple[int, str]]:
    """Page and name of every article, annex and appendix in the pages that we read."""
    for first, last in document.pages:
        for number in range(first, last + 1):
            for kind, name in _HEADING.findall(_pages(document.id)[number - 1]):
                yield number, f"{kind.capitalize()} {name.upper()}"


@pytest.mark.parametrize("document", SEARCHED, ids=lambda document: document.id)
def test_every_passage_says_what_stands_at_its_place(document: Document) -> None:
    shares = {passage.id: _share_found(passage) for passage in PASSAGES[document.id]}
    assert shares, "no passage, run: tradecore library build"
    # The rest are footnotes and raised numbers, which the readers move or write in another way.
    assert {id_: round(share, 2) for id_, share in shares.items() if share < 0.75} == {}
    assert sum(shares.values()) / len(shares) > 0.98


@pytest.mark.parametrize("document", AGREEMENT, ids=lambda document: document.id)
def test_every_article_and_annex_of_the_agreement_can_be_cited(document: Document) -> None:
    cited = {name.strip() for passage in PASSAGES[document.id] for name in passage.place.split(",")}
    headings = list(_headings(document))
    assert headings
    # An annex that consists of articles is cited by them: "Article 14-A.1" for Annex 14-A.
    whole = {name.split(".")[0].replace("Article", "Annex") for name in cited if name.startswith("Article")}
    assert [name for _, name in headings if name not in cited | whole] == []


@pytest.mark.parametrize("document", AGREEMENT, ids=lambda document: document.id)
def test_every_passage_stands_below_its_heading(document: Document) -> None:
    headings = list(_headings(document))
    wrong = []
    for passage in PASSAGES[document.id]:
        name = passage.place.split(",")[0]
        assert passage.page is not None
        before = [heading for page, heading in headings if page < passage.page][-1:]
        here = [heading for page, heading in headings if page == passage.page]
        if name not in [*before, *here] and not name.startswith("Chapter"):
            wrong.append((passage.id, passage.place))
    assert wrong == []


@pytest.mark.parametrize("document", SEARCHED, ids=lambda document: document.id)
def test_every_anchor_leads_to_the_article(document: Document) -> None:
    for passage in PASSAGES[document.id]:
        if article := re.match(r"Article (\w+)$", passage.place):
            assert passage.anchor in ("", f"art_{article[1]}"), passage.id
