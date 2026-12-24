"""Answers from the official texts, with a small library instead of the real one, which is not in the repository."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from niryat_api.assistant.guard import complete_citations
from niryat_api.assistant.schemas import Source
from niryat_api.assistant.writer import Material, TemplateWriter
from niryat_api.database.models import KnowledgePassage
from niryat_api.evaluation.library import LibraryQuestion, Place, summarise
from niryat_api.search.embedding import HashingEmbedder
from niryat_api.search.knowledge import Found
from niryat_api.search.library import LibraryIndex, LibrarySearch, open_index, texts_of, write_index
from niryat_api.services import Services
from test_assistant import ask
from tradecore.library import DocumentPassage, load_documents, path_of

DOCUMENTS = {document.id: document for document in load_documents()}
FTA = DOCUMENTS["fta-main"].link()


def passage(id_: str, place: str, heading: str, text: str, page: int | None = None) -> DocumentPassage:
    document = id_.split("/")[0]
    return DocumentPassage(
        id=id_,
        document_id=document,
        place=f"{place}, page {page}" if page else place,
        heading=heading,
        text=text,
        topics=["origin"],
        hs=["*"],
        page=page,
        anchor="" if page else place.lower().replace("article ", "art_"),
    )


PASSAGES = [
    passage(
        "fta-main/article-3.22",
        "Article 3.22",
        "Article 3.22: Record keeping requirements",
        "1. An exporter shall keep a copy of the Statement on Origin for at least five years.\n"
        "2. An importer shall keep the records of the importation for at least three years.",
        64,
    ),
    passage(
        "fta-main/article-5.16",
        "Article 5.16",
        "Article 5.16: Import checks",
        "The importing Party shall have the right to carry out import checks.",
        142,
    ),
    passage(
        "fta-origin-rules/annex-3-b",
        "Annex 3-B",
        "Annex 3-B: Product-specific rules of origin",
        "Column 1 | Column 2\n61.09 | CTH",
        3,
    ),
    passage(
        "eu-deforestation/article-9",
        "Article 9",
        "Article 9: Information requirements",
        "The operator shall collect the geolocation of all plots of land.",
    ),
    passage(
        "eu-toys/article-9", "Article 9", "Article 9: Importers", "Importers shall place only safe toys."
    ),
]


@pytest.fixture
def library(tmp_path: Path) -> LibrarySearch:
    embedder, texts = HashingEmbedder(), texts_of(DOCUMENTS, PASSAGES)
    write_index(tmp_path, embedder, texts)
    index = open_index(tmp_path, embedder, [one.id for one in PASSAGES], texts)
    assert index
    return LibrarySearch(DOCUMENTS.values(), PASSAGES, index, copies={"fta-main", "eu-deforestation"})


@pytest.fixture
def with_library(services: Services, library: LibrarySearch) -> Iterator[None]:
    services.knowledge.library = library
    yield
    services.knowledge.library = None


def test_an_index_of_other_texts_is_not_used(tmp_path: Path) -> None:
    embedder, texts, ids = HashingEmbedder(), texts_of(DOCUMENTS, PASSAGES), [one.id for one in PASSAGES]
    assert open_index(tmp_path, embedder, ids, texts) is None
    assert write_index(tmp_path, embedder, texts) == len(texts)
    assert isinstance(open_index(tmp_path, embedder, ids, texts), LibraryIndex)
    changed = [*texts[:-1], "Something else"]
    assert open_index(tmp_path, embedder, ids, changed) is None
    assert write_index(tmp_path, embedder, changed) == 1, "only the changed text gets a new vector"


async def test_a_named_article_is_found_in_the_right_law(library: LibrarySearch) -> None:
    (first, *_) = await library.search("What does Article 3.22 say?")
    assert first.passage.id == "fta-main/article-3.22" and first.is_named
    assert first.url.endswith("#page=64") and first.copy_url == "/api/v1/library/fta-main#page=64"
    (first, *_) = await library.search("What does Article 9 of the deforestation regulation ask for?")
    assert first.passage.id == "eu-deforestation/article-9"
    assert first.copy_url == "/api/v1/library/eu-deforestation#art_9"
    hits = await library.search("What does Article 9 say?")
    assert not any(hit.is_named for hit in hits), "Article 9 of which law?"


async def test_the_long_list_of_origin_rules_appears_only_by_name(library: LibrarySearch) -> None:
    """The rule of a product comes from the table in data/reference, never from this text."""
    hits = await library.search("Which product-specific rules of origin are there?", limit=5)
    assert "fta-origin-rules/annex-3-b" not in [hit.passage.id for hit in hits]
    (first, *_) = await library.search("What does Annex 3-B say?")
    assert first.passage.id == "fta-origin-rules/annex-3-b"


async def test_the_article_behind_the_best_note_is_a_candidate(
    services: Services, library: LibrarySearch
) -> None:
    note = services.knowledge.get("claims-records-checks#3")
    assert note
    hits = await library.search("Must I hold on to old papers?", note=note, limit=1)
    assert hits[0].passage.id == "fta-main/article-3.22" and hits[0].is_behind_note


@pytest.mark.parametrize(
    ("label", "url", "official", "copy"),
    [
        ("FTA Articles 3.22 and 3.24", "https://x.test", "/en/pdf#page=64", "/fta-main#page=64"),
        ("Regulation (EU) 2023/1115, Article 9", "https://x.test", "#art_9", "/eu-deforestation#art_9"),
        # Our small library has no passage of these places, so only the document is known.
        ("Regulation (EU) 2023/1115", "https://x.test", "https://x.test", "/eu-deforestation"),
        ("FTA Chapter 8", f"{FTA}#page=187", f"{FTA}#page=187", "/fta-main#page=187"),
        # A law without a copy, and a source that is no law.
        ("Regulation (EU) 2025/40", "https://x.test", "https://x.test", ""),
        ("Trade Connect ePlatform", "https://x.test", "https://x.test", ""),
    ],
)
def test_a_source_of_a_note_opens_at_its_article(
    library: LibrarySearch, label: str, url: str, official: str, copy: str
) -> None:
    note = KnowledgePassage(id="a", heading="", text="", sources=[{"label": label, "url": url}])
    page, ours = library.open_source(note)
    assert page.endswith(official) and ours == (f"/api/v1/library{copy}" if copy else "")


def test_the_article_in_the_text_of_a_note_counts_more_than_the_first_of_its_source(
    library: LibrarySearch,
) -> None:
    source = {"label": "FTA Articles 5.16 and 3.22", "url": FTA}
    note = KnowledgePassage(id="a", heading="", text="Five years (Article 3.22).", sources=[source])
    assert library.open_source(note)[1] == "/api/v1/library/fta-main#page=64"


@pytest.mark.usefixtures("with_library")
async def test_an_answer_cites_the_note_and_the_article(asha: httpx.AsyncClient) -> None:
    answer = await ask(asha, "How long must I keep records according to Article 3.22?")
    note, law = answer["sources"][:2]
    assert (note["kind"], law["kind"]) == ("note", "law")
    assert note["file_url"].startswith("/api/v1/library/fta-main")
    assert "Article 3.22, page 64: “2. An importer shall keep" in answer["text"] and "[2]" in answer["text"]
    assert law["place"] == "Article 3.22, page 64" and law["url"].endswith("#page=64")
    assert law["file_url"] == "/api/v1/library/fta-main#page=64"
    assert "not in force yet" in law["version"]


@pytest.mark.usefixtures("with_library")
async def test_an_article_without_a_note_is_quoted(asha: httpx.AsyncClient) -> None:
    answer = await ask(asha, "What does Article 5.16 say?")
    assert answer["sources"][0]["kind"] == "law"
    assert "Article 5.16, page 142: “The importing Party shall have the right" in answer["text"]


async def test_without_a_library_the_notes_still_answer(asha: httpx.AsyncClient, services: Services) -> None:
    assert services.knowledge.library is None
    answer = await ask(asha, "How long must I keep records according to Article 3.22?")
    assert "five years" in answer["text"] and {source["kind"] for source in answer["sources"]} == {"note"}


def source(number: int, heading: str, text: str, **more: Any) -> Source:
    return Source(
        number=number,
        passage_id=str(number),
        title="India-EU agreement",
        heading=heading,
        text=text,
        confidence="official",
        url="",
        publisher="",
        **more,
    )


def test_a_date_from_a_note_is_not_credited_to_the_law_alone() -> None:
    note = source(1, "When will it start?", "A start around 1 June 2027 is expected.")
    law = source(2, "Article 20.6", "It enters into force on the first day of the second month.", kind="law")
    text = "Approvals are open. It may start around 1 June 2027 [2]. The month counts [2]."
    fixed = "Approvals are open. It may start around 1 June 2027 [2][1]. The month counts [2]."
    assert complete_citations(text, [note, law]) == fixed
    assert complete_citations(fixed, [note, law]) == fixed


def test_a_table_is_cited_and_not_read_aloud() -> None:
    law = source(1, "Annex 3-B", "Column 1 | Column 2\n61.09 | CTH", kind="law", place="Annex 3-B, page 3")
    material = Material(question="What does Annex 3-B say?", language="en", sources=[law])
    assert TemplateWriter().compose(material) == "Official text: India-EU agreement, Annex 3-B, page 3 [1]"


async def test_a_cited_document_opens_in_the_browser(client: httpx.AsyncClient, services: Services) -> None:
    pdf, page, secret = (
        path_of(DOCUMENTS[id_], services.settings.shared)
        for id_ in ("fta-main", "eu-toys", "india-export-procedures")
    )
    for path in (pdf, page, secret):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.7" if path.suffix == ".pdf" else b"<p id='art_9'>Article 9</p>")
    try:
        shown = await client.get("/api/v1/library/fta-main")
        assert shown.headers["content-type"] == "application/pdf"
        assert shown.headers["content-disposition"].startswith("inline")
        law = await client.get("/api/v1/library/eu-toys")
        assert "default-src 'none'" in law.headers["content-security-policy"]
        # Its publisher has to agree first, so nobody can read our copy.
        assert (await client.get("/api/v1/library/india-export-procedures")).status_code == 404
        assert (await client.get("/api/v1/library/eu-machinery")).status_code == 404
        assert (await client.get("/api/v1/library/..%2Fsecrets")).status_code == 404
        listed = {one["id"]: one for one in (await client.get("/api/v1/library")).json()}
    finally:
        for path in (pdf, page, secret):
            path.unlink()
    assert listed["fta-main"]["is_available"] and "not in force yet" in listed["fta-main"]["note"]
    assert (listed["fta-main"]["kind"], listed["fta-main"]["name"]) == ("agreement", "Chapters 1 to 20")
    assert listed["fta-main"]["is_pdf"] and not listed["eu-toys"]["is_pdf"]
    assert not listed["india-export-procedures"]["is_available"]
    assert not listed["india-export-procedures"]["is_searched"]


async def test_the_measurement_counts_places_and_notes(library: LibrarySearch) -> None:
    laws = await library.search("What does Article 3.22 say?")
    right = LibraryQuestion(id="a", question="?", places=["fta-main/article-3.22"], says="five years")
    other = LibraryQuestion(id="b", question="?", places=["fta-main/article-3.2"])
    places = [Place(question, Found([], laws), 1.0, 0.5) for question in (right, other)]
    assert summarise(places)["right place in the law, first"] == 0.5
