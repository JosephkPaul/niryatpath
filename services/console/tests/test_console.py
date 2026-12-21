"""Runs the pages like Streamlit does, without a browser."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import niryat_console
import pyarrow as pa
import pytest
from niryat_api.database.models import KnowledgePassage
from niryat_api.search.embedding import HashingEmbedder
from niryat_api.search.knowledge import KnowledgeSearch
from niryat_api.search.lexical import Bm25
from niryat_api.search.sources import LocalSource
from niryat_api.search.vectors import FaissStore
from niryat_console.laboratory import explain
from niryat_console.warehouse import DatabricksSql, DuckDb
from streamlit.testing.v1 import AppTest

PAGES = Path(niryat_console.__file__).parent / "pages"


def test_sectors_add_up_to_the_whole() -> None:
    sectors = DuckDb().query("sectors", {})
    assert sectors["share_of_saving"].sum() == pytest.approx(1)
    assert sectors["yearly_saving_eur"].is_monotonic_decreasing


def test_products_have_a_running_share() -> None:
    warehouse = DuckDb()
    everything = warehouse.query("products", {"sector": "All sectors"})
    assert everything["running_share"].iloc[-1] == pytest.approx(1)
    assert everything["position"].tolist() == list(range(1, len(everything) + 1))
    sector = everything["sector"].iloc[0]
    assert set(warehouse.query("products", {"sector": sector})["sector"]) == {sector}


def test_a_databricks_app_asks_the_sql_warehouse(monkeypatch: pytest.MonkeyPatch) -> None:
    from databricks import sql
    from databricks.sdk import core

    opened: list[dict[str, Any]] = []
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall_arrow.return_value = pa.table({"sector": ["Textiles"]})
    monkeypatch.setattr(sql, "connect", lambda **address: opened.append(address) or connection)
    # The real class asks the host for its metadata, and this host does not exist.
    monkeypatch.setattr(core, "Config", lambda: MagicMock(host="https://workspace.example.com"))

    warehouse = DatabricksSql("abc123")
    for _ in range(2):
        assert warehouse.query("sectors", {})["sector"].tolist() == ["Textiles"]
    # A connection per query: one that stays open for days would end with its token.
    assert [address["http_path"] for address in opened] == ["/sql/1.0/warehouses/abc123"] * 2
    assert opened[0]["server_hostname"] == "workspace.example.com"
    assert "FROM chapter_summary" in cursor.execute.call_args.args[0]


def test_markets_page_reacts_to_the_sector() -> None:
    page = AppTest.from_file(str(PAGES / "markets.py"), default_timeout=30).run()
    assert not page.exception
    whole = page.metric[0].value
    page.selectbox[0].select_index(1).run()
    assert not page.exception
    assert page.metric[0].value != whole


async def test_laboratory_keeps_the_rank_of_every_step() -> None:
    texts = ["Wood must be legal", "Fees for shrimp", "Certificates for furniture"]
    notes = [
        KnowledgePassage(id=str(n), title="Note", heading=text, text=text, hs=[], topics=[])
        for n, text in enumerate(texts)
    ]
    embedder = HashingEmbedder()
    source = LocalSource([n.id for n in notes], Bm25(texts), FaissStore(embedder.documents(texts)), embedder)
    result = await explain(KnowledgeSearch({n.id: n for n in notes}, source), "certficates for furniture")
    assert result.corrected == "certificate for furniture"
    assert (result.rows[0].heading, result.rows[0].by_words, result.rows[0].final) == (texts[2], 1, 1)
    assert any(row.by_words is None and row.by_meaning for row in result.rows)


def test_evaluation_page_hides_test_questions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def row(name: str, split: str, passed: bool) -> dict[str, object]:
        return {
            "id": name,
            "split": split,
            "passed": passed,
            "answer": f"Answer of {name}",
            "missing": ["x"],
            "forbidden": [],
            "topics": [],
        }

    run = {
        "made": "2026-12-21",
        "setup": {"llm": "offline"},
        "numbers": {"pass_rate": 0.5},
        "results": [row("a", "dev", False), row("secret", "test", False), row("c", "dev", True)],
    }
    (tmp_path / "run.json").write_text(json.dumps(run), encoding="utf-8")
    monkeypatch.setenv("NIRYAT_EVALS_DIR", str(tmp_path))
    page = AppTest.from_file(str(PAGES / "evaluation.py"), default_timeout=30).run()
    assert not page.exception
    assert [part.label for part in page.expander] == ["a"]
    assert not any("secret" in text.value for text in page.markdown)
