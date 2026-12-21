"""The queries of the dashboard run on the published marts, and every chart asks for columns that exist."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest
from tradecore.reference import data_dir

BUILD = Path(__file__).parents[1] / "dashboards" / "build.py"


def test_the_file_is_up_to_date() -> None:
    module = runpy.run_path(str(BUILD))
    assert module["FILE"].read_text(encoding="utf-8") == module["content"](), f"run python {BUILD}"


def test_every_widget_finds_its_columns() -> None:
    duckdb, sqlglot = pytest.importorskip("duckdb"), pytest.importorskip("sqlglot")
    database = duckdb.connect()
    for table in ("opportunity", "chapter_summary"):
        database.read_csv(str(data_dir() / "marts" / f"{table}.csv.gz")).create(table)
    database.read_csv(str(data_dir() / "knowledge" / "product_names.csv")).create("product_names")
    days = "event_date DATE, answers BIGINT, answered_share DOUBLE, helpful_share DOUBLE, cost_usd DOUBLE"
    database.execute(f"CREATE TABLE assistant_daily ({days})")

    module = runpy.run_path(str(BUILD))
    columns = {
        name: set(database.sql(sqlglot.transpile(sql, read="databricks", write="duckdb")[0]).columns)
        for name, sql in module["DATASETS"].items()
    }
    checked = 0
    for page in module["dashboard"]()["pages"]:
        for item in page["layout"]:
            for query in item["widget"].get("queries", []):
                asked = {field["name"] for field in query["query"]["fields"]}
                assert asked <= columns[query["query"]["datasetName"]]
                checked += 1
    assert checked == 8
