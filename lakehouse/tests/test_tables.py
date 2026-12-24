"""Needs no Spark."""

from pathlib import Path

import pytest
from niryat_lakehouse.landing import copy_documents, write_invented_events
from niryat_lakehouse.tables import LAYER_OF, gold_statements, qualify
from tradecore.library import load_documents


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
