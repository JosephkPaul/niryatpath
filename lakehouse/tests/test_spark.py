"""The complete run on open-source Spark. In Docker: docker compose --profile lakehouse run --rm spark-tests"""

from __future__ import annotations

import csv
import gzip
import json
import math
import os
import time
from typing import TYPE_CHECKING

import pytest
from conftest import official_passages
from tradecore.library import load_documents
from tradecore.reference import data_dir

F = pytest.importorskip("pyspark.sql.functions", reason="needs Spark, see lakehouse/README.md")

if TYPE_CHECKING:
    from conftest import Lake
    from pyspark.sql import DataFrame

pytestmark = pytest.mark.spark


@pytest.mark.parametrize("table", ["product_duty", "opportunity", "chapter_summary"])
def test_spark_and_duckdb_agree(lake: Lake, table: str) -> None:
    """The applications read files that DuckDB made. Spark must come to the same numbers with the same SQL."""
    with gzip.open(data_dir() / "marts" / f"{table}.csv.gz", "rt", encoding="utf-8") as file:
        expected = list(csv.DictReader(file))
    key = "chapter" if table == "chapter_summary" else "hs6"
    actual = {row[key]: row.asDict() for row in lake.spark.table(f"gold.{table}").collect()}
    assert len(actual) == len(expected)
    different = []
    for row in expected:
        for name, text in row.items():
            value = actual[row[key]][name]
            if text == "" or value is None:
                same = text == "" and value is None
            elif isinstance(value, str):
                same = value == text
            else:
                same = math.isclose(float(value), float(text), rel_tol=1e-9)
            if not same:
                different.append((row[key], name, text, value))
    assert not different, f"{len(different)} values differ"


def test_broken_rows_are_kept_with_the_reason(lake: Lake) -> None:
    rows = (
        lake.spark.table("silver.answers_quarantine").select("event_id", "broken_rules").distinct().collect()
    )
    assert len(rows) == lake.invented["broken"]
    assert {tuple(row["broken_rules"]) for row in rows} == {("cost_is_not_negative",)}
    assert lake.spark.table("silver.tariff_lines_quarantine").count() == 0


def test_the_library_holds_exactly_the_official_texts(lake: Lake) -> None:
    rows = {row["id"]: row for row in lake.spark.table("gold.library").collect()}
    documents = {document.id: document for document in load_documents()}
    expected = official_passages()
    assert len(rows) == len(expected)
    for passage in expected:
        row, document = rows[passage.id], documents[passage.document_id]
        assert (row["place"], row["heading"], row["text"], row["page"]) == (
            passage.place,
            passage.heading,
            passage.text,
            passage.page,
        )
        assert (row["topics"], row["hs"], row["version"]) == (passage.topics, passage.hs, document.version)
        assert row["link"] == document.link(passage.page, passage.anchor)
    assert all(documents[row["document_id"]].is_searched for row in rows.values())
    assert lake.spark.table("silver.passages_quarantine").count() == 0


def test_a_missing_article_or_a_repeated_text_is_noticed(lake: Lake) -> None:
    from niryat_lakehouse import quality, transforms

    passages, documents = lake.spark.table("silver.passages"), lake.spark.table("silver.documents")
    lost = passages.first()

    def broken(changed: DataFrame) -> dict[str, set[str]]:
        check = quality.checked(transforms.library_check(changed, documents), quality.LIBRARY)
        return {row["document_id"]: set(row["broken_rules"]) for row in quality.bad(check).collect()}

    assert broken(passages) == {}
    article = lost["place"].split(", page")[0]
    same_article = (F.col("document_id") == lost["document_id"]) & F.col("place").startswith(article)
    assert broken(passages.where(~same_article)) == {
        lost["document_id"]: {"all_passages_arrived", "all_places_arrived"}
    }
    twice = passages.unionByName(passages.where(F.col("id") == lost["id"]))
    assert broken(twice) == {lost["document_id"]: {"all_passages_arrived", "no_text_twice"}}


def test_a_new_version_of_a_document_replaces_the_old_text(lake: Lake) -> None:
    from niryat_lakehouse import transforms

    passages, documents = lake.spark.table("silver.passages"), lake.spark.table("silver.documents")
    changed = documents.first()["id"]
    newer = documents.withColumn(
        "made_from", F.when(F.col("id") == changed, "newer").otherwise(F.col("made_from"))
    )
    left = transforms.library(passages, newer)
    assert left.where(F.col("document_id") == changed).count() == 0
    assert left.count() == passages.where(F.col("document_id") != changed).count()


def test_events_are_counted_once_and_late_ratings_arrive(lake: Lake) -> None:
    answers = lake.spark.table("silver.answers")
    assert answers.count() == answers.select("event_id").distinct().count() == lake.invented["events"]
    assert answers.where("rating IS NOT NULL").count() == lake.invented["late_ratings"]


def test_history_of_exporters_has_no_gaps(lake: Lake) -> None:
    history = lake.spark.table("silver.exporters")
    history.createOrReplaceTempView("history")
    assert history.where("__END_AT IS NULL").count() == 60
    broken = lake.spark.sql("""
        SELECT * FROM (
            SELECT *, LEAD(__START_AT) OVER (PARTITION BY user_ref ORDER BY __START_AT) AS next_from FROM history
        ) WHERE next_from IS DISTINCT FROM __END_AT
    """)
    assert broken.count() == 0
    # One person can move to the state where they already are, which is no change.
    assert 60 < history.count() <= 60 + lake.invented["moves"]


def test_a_new_file_changes_only_its_rows(lake: Lake) -> None:
    from niryat_lakehouse import open_source
    from niryat_lakehouse.tables import IMPORTS

    imports = "silver.eu_imports_hs6"
    before = lake.spark.table(imports).count()
    raw_before = lake.spark.table("bronze.imports").count()

    def arrive(name: str, value: str, age_seconds: int) -> None:
        path = lake.landing / "imports" / "year_2025" / name
        path.write_text(
            f"hs6,partner,year,value_eur,quantity_100kg\n610910,IN,2025,{value},10\n", encoding="utf-8"
        )
        moment = time.time() - age_seconds
        os.utime(path, (moment, moment))
        open_source.ingest(lake.spark, lake.landing, lake.warehouse, IMPORTS)
        open_source.refine(lake.spark)

    def value() -> float:
        return float(
            lake.spark.table(imports)
            .where("hs6 = '610910' AND partner = 'IN' AND year = 2025")
            .first()["value_eur"]
        )

    original = value()
    arrive("correction.csv", "123.5", -60)
    assert value() == 123.5
    arrive("old_file_that_comes_late.csv", str(original), 10**7)
    assert value() == 123.5, "an older file must not undo a correction"
    arrive("broken.csv", "a lot", 0)
    assert value() == 123.5
    assert lake.spark.table("silver.eu_imports_hs6_quarantine").count() == 1
    assert lake.spark.table(imports).count() == before
    assert lake.spark.table("bronze.imports").count() == raw_before + 3, "every file is read exactly once"

    # The next run of the gold tables takes the correction with it. Other tests rely on that too: they share this lake.
    open_source.aggregate(lake.spark)
    assert lake.spark.table("gold.opportunity").where("hs6 = '610910'").first()["india_eur"] == 124


def test_a_new_field_does_not_stop_the_load(lake: Lake) -> None:
    """The invented app sends ``channel`` from the second week on. We ignore it until someone adds it to the feed."""
    with gzip.open(sorted((lake.landing / "answers").glob("*.gz"))[-1], "rt", encoding="utf-8") as file:
        assert "channel" in json.loads(file.readline())
    assert "channel" not in lake.spark.table("silver.answers").columns


def test_time_travel_shows_the_table_before_the_correction(lake: Lake) -> None:
    history = lake.spark.sql("DESCRIBE HISTORY silver.eu_imports_hs6").collect()
    assert history[0]["operation"] == "MERGE"
    first = lake.spark.sql(
        "SELECT value_eur FROM silver.eu_imports_hs6 VERSION AS OF 1 WHERE hs6 = '610910' AND partner = 'IN' AND year = 2025"
    )
    assert first.first()[0] > 1_000_000
