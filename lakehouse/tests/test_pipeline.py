"""Runs the real files of the Databricks pipeline on open-source Spark, with a stand-in for the Lakeflow runtime."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from conftest import Lake
    from lakeflow import Pipeline

pytestmark = pytest.mark.spark
FILES = Path(__file__).parents[1] / "pipelines"
SCHEMAS = {layer: f"dev_asha_{layer}" for layer in ("bronze", "silver", "gold")}


@pytest.fixture(scope="module")
def pipeline(lake: Lake) -> Pipeline:
    from lakeflow import Pipeline

    for schema in SCHEMAS.values():
        lake.spark.sql(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    conf = {f"niryat.{layer}": schema for layer, schema in SCHEMAS.items()}
    pipeline = Pipeline(lake.spark, conf | {"niryat.landing": str(lake.landing)})
    pipeline.load(*sorted(FILES.glob("*.*")))
    pipeline.run()
    return pipeline


@pytest.mark.parametrize(
    "table",
    [
        "silver.tariff_lines",
        "silver.eu_imports_hs6",
        "silver.answers",
        "silver.answers_quarantine",
        "silver.staging_curve",
        "silver.notes",
        "silver.passages",
        "silver.documents",
        "silver.library_check",
        "silver.exporters",
        "gold.product_duty",
        "gold.opportunity",
        "gold.chapter_summary",
        "gold.product_names",
        "gold.library",
    ],
)
def test_the_pipeline_builds_the_same_tables_as_the_open_source_run(
    pipeline: Pipeline, lake: Lake, table: str
) -> None:
    layer, name = table.split(".")
    ours, theirs = lake.spark.table(table), lake.spark.table(f"{SCHEMAS[layer]}.{name}")
    unstable = {"ingested_at", "source_file", "file_time", "_rescued_data"}
    columns = sorted(set(ours.columns) - unstable)
    assert set(columns) == set(theirs.columns) - unstable
    ours, theirs = ours.select(columns), theirs.select(columns)
    assert ours.count() == theirs.count()
    assert ours.exceptAll(theirs).count() == 0


def test_the_sql_views_count_every_answer(pipeline: Pipeline, lake: Lake) -> None:
    days = lake.spark.table(f"{SCHEMAS['gold']}.assistant_daily").collect()
    assert sum(day["answers"] for day in days) == lake.invented["events"]
    assert all(0 < day["answered_share"] <= 1 for day in days)
    demand = lake.spark.table(f"{SCHEMAS['gold']}.demand_by_state")
    known = lake.spark.table("silver.answers").where("product_code IS NOT NULL").count()
    # The first snapshot was taken on the first day, so every question finds exactly one version of its exporter.
    assert demand.agg({"questions": "sum"}).first()[0] == known
