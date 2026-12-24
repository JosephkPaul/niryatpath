"""Needs no Spark."""

import shutil
from pathlib import Path

import pytest
from niryat_lakehouse.landing import copy_documents, write_invented_events, write_library, write_reference
from niryat_lakehouse.tables import LAYER_OF, gold_statements, qualify
from tradecore.knowledge import load_passages
from tradecore.library import DocumentPassage, load_documents
from tradecore.reference import data_dir


def test_only_known_tables_get_a_schema() -> None:
    sql = "WITH world AS (SELECT * FROM eu_imports_hs6) SELECT * FROM world JOIN opportunity AS o USING (hs6)"
    expected = "WITH world AS (SELECT * FROM silver.eu_imports_hs6) SELECT * FROM world JOIN gold.opportunity AS o USING (hs6)"
    assert qualify(sql) == expected


def test_gold_tables_are_built_in_order() -> None:
    names = [table for table, _ in gold_statements()]
    assert names == [table for table, schema in LAYER_OF.items() if schema == "gold"]


def test_invented_events_are_the_same_every_time(tmp_path: Path) -> None:
    first = write_invented_events(tmp_path / "a", days=3)
    assert write_invented_events(tmp_path / "b", days=3) == first
    one, two = (sorted((tmp_path / name).rglob("*.gz")) for name in "ab")
    assert [path.name for path in one] == [path.name for path in two]


def test_only_short_pdf_files_that_may_be_searched_go_to_genie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdfium = pytest.importorskip("pypdfium2")
    shared = tmp_path / "shared"
    allowed = [
        document for document in load_documents() if document.is_searched and document.reader == "treaty"
    ]
    forbidden = [document for document in load_documents() if document.file and not document.may_be_shown]
    assert forbidden, "the Handbook of Procedures"
    monkeypatch.setattr("niryat_lakehouse.landing.MOST_PAGES", 2)
    for number, document in enumerate([*allowed, *forbidden]):
        path = shared / "documents" / document.file
        path.parent.mkdir(parents=True, exist_ok=True)
        pdf = pdfium.PdfDocument.new()
        for _ in range(3 if number == 0 else 1):
            pdf.new_page(100, 100)
        pdf.save(path)
    copied, too_long = copy_documents(tmp_path / "out", load_documents(), shared)
    assert len(copied) == len(allowed) - 1
    assert len(too_long) == 1
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == sorted(copied)


def test_a_text_that_did_not_change_keeps_its_file_name(tmp_path: Path) -> None:
    """Otherwise Databricks would read, and embed, thousands of equal passages again."""
    (document,) = [document for document in load_documents() if document.id == "fta-main"]
    first, second = (
        DocumentPassage(
            id=f"fta-main/article-{n}",
            document_id="fta-main",
            place=f"Article {n}",
            heading="",
            text=text,
            topics=(),
            hs=(),
        )
        for n, text in (("3.18", "An exporter makes it out."), ("3.22", "Five years."))
    )

    def names(*passages: DocumentPassage) -> list[str]:
        write_library(tmp_path, [document], passages)
        return [file.name for file in (tmp_path / "passages").iterdir()]

    before = names(first, second)
    assert names(first, second) == before
    assert names(first, second.model_copy(update={"text": "Six years."})) != before


def test_changed_product_names_get_a_new_file_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    shutil.copytree(data_dir(), data)
    monkeypatch.setattr("niryat_lakehouse.landing.data_dir", lambda: data)

    def names() -> list[str]:
        write_reference(tmp_path / "landing")
        return [file.name for file in (tmp_path / "landing" / "product_names").iterdir()]

    before = names()
    assert len(before) == 1
    assert names() == before
    with (data / "knowledge" / "product_names.csv").open("a", encoding="utf-8") as file:
        file.write("999999,A new product,,\n")
    after = names()
    assert len(after) == 1
    assert after != before


def test_changed_notes_get_a_new_file_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Auto Loader reads each name only once, so it would never see a corrected note under the old name."""

    def names() -> list[str]:
        write_reference(tmp_path)
        return [file.name for file in (tmp_path / "notes").iterdir()]

    before = names()
    assert len(before) == 1
    assert names() == before
    first, *others = load_passages()
    corrected = [first.model_copy(update={"text": "Corrected."}), *others]
    monkeypatch.setattr("niryat_lakehouse.landing.load_passages", lambda: corrected)
    after = names()
    assert len(after) == 1
    assert after != before
