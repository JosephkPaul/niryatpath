"""The list of official documents, the download and the search index."""

from __future__ import annotations

import gzip
import hashlib
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from tradecore import library
from tradecore.cli import main
from tradecore.compliance import load_requirements
from tradecore.documents import build
from tradecore.knowledge import load_passages
from tradecore.library import (
    Document,
    Part,
    index_path,
    load_document_passages,
    load_documents,
    path_of,
    why_not_searchable,
)
from tradecore.sources import ChecksumError, checked_files, fetch_missing

# The real list --------------------------------------------------------------------------------------------------------

#: Subjects of the agreement that our own notes do not have.
MORE_TOPICS = {
    "competition",
    "digital",
    "disputes",
    "intellectual-property",
    "services",
    "sustainability",
    "trade-remedies",
    "transparency",
}


def test_every_document_can_be_cited_and_checked() -> None:
    documents = load_documents()
    assert len({document.file for document in documents if document.file}) > 45
    for document in documents:
        assert document.url.startswith("https://"), document.id
        assert date.fromisoformat(document.version) <= date.today(), document.id
        assert all((document.title, document.short_title, document.publisher, document.licence)), document.id
        assert bool(document.file) == bool(re.fullmatch(r"[0-9a-f]{64}", document.sha256)), document.id
        assert document.file or document.reader is None, (
            f"{document.id}: a page that is only linked is not read"
        )
        assert bool(document.pages) == (document.reader in ("treaty", "handbook")), document.id


def test_topics_are_the_words_that_the_notes_use() -> None:
    known = {topic for passage in load_passages() for topic in passage.topics} | MORE_TOPICS
    for document in load_documents():
        used = {*document.topics, *(topic for part in document.parts for topic in part.topics)}
        assert used <= known, f"{document.id}: {used - known}"
        assert document.topics or all(part.topics for part in document.parts), document.id


#: Rules whose source has no number, or cites a law that only changes another one.
CITED_WITHOUT_NUMBER = {
    "medicines": "guidance-medicines",
    "animal-products": "guidance-food-entry",
    "cbam": "eu-cbam",
}
#: The ban on Russian iron in steel products is an article of a law that we cite for crude oil only.
ONLY_IN_THE_LAW = {"eu-russia-sanctions": {"72-73"}}


def test_a_law_is_offered_for_the_products_of_the_rules_that_cite_it() -> None:
    """Otherwise the assistant would show the toy law to somebody who exports shirts."""
    documents = {document.id: document for document in load_documents()}
    expected: dict[str, set[str]] = {}
    for rule in load_requirements():
        numbers = re.findall(r"\b\d{2,4}/\d{1,4}\b", rule.source.label)
        cited = [
            id for id, d in documents.items() if any(n in d.title for n in numbers) and d.reader == "eu-law"
        ]
        for id in {*cited, CITED_WITHOUT_NUMBER.get(rule.id, "")} - {""}:
            expected.setdefault(id, set()).update(rule.hs)
    assert len(expected) > 25
    for id, codes in expected.items():
        document = documents[id]
        offered = {*document.hs, *(code for part in document.parts for code in part.hs)}
        assert offered == codes | ONLY_IN_THE_LAW.get(id, set()), id
    assert documents["eu-toys"].hs == ["9503"]


def test_a_link_opens_the_cited_place() -> None:
    documents = {document.id: document for document in load_documents()}
    agreement, law = documents["fta-main"], documents["eu-cbam"]
    assert agreement.link(page=64).endswith("/ST-13066-2026-ADD-1/en/pdf#page=64")
    assert agreement.link().endswith("/ST-13066-2026-ADD-1/en/pdf")
    assert (
        law.link(anchor="art_2")
        == f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{law.number}#art_2"
    )
    assert "#" not in law.link()


@pytest.mark.parametrize(
    ("part", "name", "group", "covered"),
    [
        ("Articles", "Article 7", "Articles", True),
        ("Articles 5-30", "Article 5a", "Articles", True),
        ("Articles 5-30", "Article 31", "Articles", False),
        ("Articles 3.4-3.16", "Article 3.10", "Chapter 3", True),
        ("Annex 3-A, Notes 5-8", "Annex 3-A, Note 7", "Annex 3-A", True),
        ("Annex 3-A, Notes 5-8", "Annex 3-A, Note 4", "Annex 3-A", False),
        ("Chapter 3", "Article 3.22", "Chapter 3", True),
        ("Annex I", "Annex II", "Annex II", False),
    ],
)
def test_parts_of_a_document(part: str, name: str, group: str, covered: bool) -> None:
    assert Part(name=part).covers(name, group) is covered


# A small library ------------------------------------------------------------------------------------------------------

LAW = """<html><body><div id="art_1"><p class="title-article-norm">Article 1</p>
<p class="norm">Shirts have a label.</p></div><div id="art_2"><p class="title-article-norm">Article 2</p>
<p class="norm">{text}</p></div></body></html>"""
PAGE = "<html><body><main><p>Labels are easy.</p></main></body></html>"

LIST = """
templates:
  law: &law
    kind: eu-law
    publisher: Somebody
    url: "https://example.org/{{number}}#{{anchor}}"
    download: "https://example.org/files/{{number}}"
    accept: application/xhtml+xml
    file: "laws/{{number}}.html"
    version: "2026-01-31"
    licence: free
    reader: eu-law
documents:
  - <<: *law
    id: labels
    number: 32026R0001
    title: Labels
    short_title: Label Regulation
    sha256: {law}
    topics: [textiles]
    hs: ["61-62"]
    parts: [{{name: Article 2, topics: [labelling]}}, Articles]
  - id: page
    title: About labels
    short_title: Page about labels
    kind: eu-law
    publisher: Somebody
    url: https://example.org/page
    accept: text/html
    file: page.html
    sha256: {page}
    version: "2026-01-31"
    licence: free
    reader: web-page
  - id: link
    title: Refuses automated requests
    short_title: Link
    kind: eu-law
    publisher: Somebody
    url: https://example.org/link
    version: "2026-01-31"
    licence: only linked
"""


class SmallLibrary:
    """A list with a law, a web page and a link, and the website that they come from."""

    def __init__(self, folder: Path) -> None:
        self.data, self.shared = folder / "data", folder / "shared"
        self.website = {
            "https://example.org/files/32026R0001": LAW.format(text="It names the fibres.").encode(),
            "https://example.org/page": PAGE.encode(),
        }
        self.requests: list[tuple[str, str]] = []
        self.write_list()

    def write_list(self) -> None:
        law, page = (hashlib.sha256(content).hexdigest() for content in self.website.values())
        path = self.data / "library" / "example.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(LIST.format(law=law, page=page), encoding="utf-8")
        load_documents.cache_clear()

    def download(self, url: str, accept: str) -> bytes:
        self.requests.append((url, accept))
        if url not in self.website:
            raise ConnectionError("The website does not answer.")
        return self.website[url]

    def fetch(self) -> dict[str, Exception | None]:
        documents = load_documents("example")
        return {d.id: error for d, error in fetch_missing(documents, self.shared, self.download)}

    def files(self) -> set[str]:
        return {path.name for path in self.shared.rglob("*") if path.is_file()}


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SmallLibrary]:
    monkeypatch.setenv("TRADECORE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("TRADECORE_SHARED", str(tmp_path / "shared"))
    yield SmallLibrary(tmp_path)
    load_documents.cache_clear()


def test_the_list_fills_in_numbers_and_refuses_double_ids(small: SmallLibrary) -> None:
    law, *_ = load_documents("example")
    assert (law.file, law.download) == ("laws/32026R0001.html", "https://example.org/files/32026R0001")
    assert law.parts == [Part(name="Article 2", topics=["labelling"]), Part(name="Articles")]
    path = small.data / "library" / "example.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("id: page", "id: labels"), encoding="utf-8")
    load_documents.cache_clear()
    with pytest.raises(ValueError, match="same id"):
        load_documents("example")


def test_fetch_downloads_only_what_is_missing(small: SmallLibrary) -> None:
    assert small.fetch() == {"labels": None, "page": None}
    assert sorted(small.requests) == [
        ("https://example.org/files/32026R0001", "application/xhtml+xml"),
        ("https://example.org/page", "text/html"),
    ]
    law, page, _ = load_documents("example")
    path_of(law, small.shared).unlink()
    path_of(page, small.shared).write_bytes(b"changed by hand")
    small.requests.clear()
    assert small.fetch() == {"labels": None}
    assert path_of(page, small.shared).read_bytes() == b"changed by hand"
    assert small.files() == {"32026R0001.html", "page.html"}


def test_a_changed_or_missing_file_does_not_stop_the_others(small: SmallLibrary) -> None:
    small.website["https://example.org/files/32026R0001"] += b"<!-- corrigendum -->"
    failed = small.fetch()
    assert isinstance(failed["labels"], ChecksumError) and failed["page"] is None
    del small.website["https://example.org/files/32026R0001"]
    assert isinstance(small.fetch()["labels"], ConnectionError)
    assert small.files() == {"page.html"}


def test_the_index_gives_every_passage_its_place(small: SmallLibrary) -> None:
    small.fetch()
    counts: dict[str, int] = {}
    total = build.build(small.shared, "example", lambda document, count: counts.update({document.id: count}))
    assert (total, counts) == (3, {"labels": 2, "page": 1})
    first, second, page = load_document_passages(small.shared, "example")
    assert (second.id, second.place, second.anchor, second.page) == (
        "labels/article-2",
        "Article 2",
        "art_2",
        None,
    )
    assert (second.topics, second.hs) == (["labelling"], ["61-62"])
    assert (first.topics, first.text) == (["textiles"], "Shirts have a label.")
    assert (page.id, page.place, page.hs) == ("page/about-labels", "About labels", ["*"])
    assert why_not_searchable(small.shared, "example") == {}


def test_an_index_that_does_not_fit_says_why(small: SmallLibrary) -> None:
    def reasons() -> dict[str, str]:
        return {
            id: reason.split(",")[0] for id, reason in why_not_searchable(small.shared, "example").items()
        }

    assert load_document_passages(small.shared, "example") == ()
    assert reasons() == {"labels": "not downloaded", "page": "not downloaded"}
    small.fetch()
    assert reasons() == {"labels": "not indexed yet", "page": "not indexed yet"}
    build.build(small.shared, "example")

    small.website["https://example.org/files/32026R0001"] = LAW.format(text="A new text.").encode()
    small.write_list()
    assert [p.document_id for p in load_document_passages(small.shared, "example")] == ["page"]
    assert reasons() == {"labels": "changed since it was indexed"}

    index_path(small.shared, "example").write_bytes(gzip.compress(b'{"made_from": {}'))
    assert load_document_passages(small.shared, "example") == ()
    assert reasons() == {"labels": "not indexed yet", "page": "not indexed yet"}


def test_a_text_is_not_searched_before_its_publisher_agrees(small: SmallLibrary) -> None:
    small.fetch()
    build.build(small.shared, "example")
    path = small.data / "library" / "example.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("reader: web-page", "reader: web-page\n    may_be_shown: false"), "utf-8")
    load_documents.cache_clear()
    assert {p.document_id for p in load_document_passages(small.shared, "example")} == {"labels"}
    assert why_not_searchable(small.shared, "example") == {}
    assert build.build(small.shared, "example") == 2


def test_a_new_reader_makes_all_passages_again(small: SmallLibrary, monkeypatch: pytest.MonkeyPatch) -> None:
    small.fetch()
    build.build(small.shared, "example")
    read: list[str] = []

    def read_passages(document: Document, path: Path) -> list[library.DocumentPassage]:
        read.append(document.id)
        return []

    monkeypatch.setattr(build, "read_passages", read_passages)
    assert (build.build(small.shared, "example"), read) == (3, [])
    monkeypatch.setattr(library, "READER_VERSION", library.READER_VERSION + 1)
    assert load_document_passages(small.shared, "example") == ()
    assert (build.build(small.shared, "example"), read) == (0, ["labels", "page"])


def test_a_file_that_differs_from_the_list_is_not_indexed(small: SmallLibrary) -> None:
    small.fetch()
    law, *_ = load_documents("example")
    path_of(law, small.shared).write_text("<html>another text</html>", encoding="utf-8")
    with pytest.raises(ChecksumError, match=r"laws/32026R0001\.html"):
        build.build(small.shared, "example")
    assert small.files() == {"32026R0001.html", "page.html"}


def test_a_part_that_no_article_has_is_an_error(small: SmallLibrary) -> None:
    small.fetch()
    law, *_ = load_documents("example")
    wrong = law.model_copy(update={"parts": [Part(name="Article 22")]})
    with pytest.raises(ValueError, match="labels has no 'Article 22'"):
        build.read_passages(wrong, path_of(law, small.shared))


def test_status_and_build_from_the_command_line(
    small: SmallLibrary, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A clone without a shared folder gets one next to its data."""
    monkeypatch.delenv("TRADECORE_SHARED")
    monkeypatch.setattr(library, "shared_dir", lambda: None)
    small.fetch()
    main(["library", "build", "--agreement", "example"])
    law, page, _ = load_documents("example")
    path_of(law, small.shared).unlink()
    path_of(page, small.shared).write_bytes(b"changed by hand")
    capsys.readouterr()
    main(["library", "status", "--agreement", "example"])
    labels, about, link, total = capsys.readouterr().out.splitlines()
    assert labels.endswith("not downloaded, run: tradecore library fetch")
    assert "The checksum of page.html is" in about
    assert link.endswith("only linked")
    assert total == f"3 passages, {small.shared}"


def test_reference_files_need_all_their_documents(small: SmallLibrary) -> None:
    (small.data / "library" / "example.yaml").rename(small.data / "library" / "india-eu.yaml")
    with pytest.raises(FileNotFoundError, match="tradecore library fetch"):
        checked_files({"labels"}, small.shared)
    file = small.shared / "documents" / "laws" / "32026R0001.html"
    file.parent.mkdir(parents=True)
    file.write_text("another text", encoding="utf-8")
    with pytest.raises(ChecksumError):
        checked_files({"labels"}, small.shared)
