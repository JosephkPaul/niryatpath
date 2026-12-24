"""Runs the whole lakehouse on open-source Spark and Delta Lake, for example in Docker.

What Databricks does for you is written out here: a file stream with a checkpoint instead of Auto Loader, filters
instead of expectations, MERGE instead of AUTO CDC, and a loop instead of a pipeline graph.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from niryat_lakehouse import history, quality, transforms
from niryat_lakehouse.tables import (
    ANSWERS,
    CHAPTERS,
    DOCUMENTS,
    EXPORTERS,
    FEEDS,
    IMPORTS,
    NOTES,
    PASSAGES,
    PRODUCT_NAMES,
    TARIFF_LINES,
    Feed,
    gold_statements,
)

log = logging.getLogger("niryat_lakehouse")
SCHEMAS = ("bronze", "silver", "gold")


def session(warehouse: Path, *, app: str = "niryat-lakehouse") -> SparkSession:
    from delta import configure_spark_with_delta_pip

    tables = warehouse / "tables"
    builder = (
        SparkSession.builder.appName(app)
        .master("local[*]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.warehouse.dir", str(tables))
        .config("spark.sql.sources.default", "delta")  # like Databricks
        .config("spark.driver.memory", "2g")
        # The defaults (200 and 50 parts) are for a cluster. On one machine they only add thousands of tiny tasks.
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.databricks.delta.snapshotPartitions", "2")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.enabled", "false")
        .config("spark.databricks.delta.properties.defaults.enableChangeDataFeed", "true")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    for schema in SCHEMAS:
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        # The catalog lives in memory. Everything else about a Delta table is in its folder, so we only name it again.
        for log_folder in sorted((tables / f"{schema}.db").glob("*/_delta_log")):
            folder = log_folder.parent
            spark.sql(f"CREATE TABLE IF NOT EXISTS {schema}.{folder.name} USING delta LOCATION '{folder}'")
    return spark


def ingest(spark: SparkSession, landing: Path, warehouse: Path, feed: Feed) -> None:
    """Bronze: append every new file once. The checkpoint remembers which files are done."""
    reader = spark.readStream.format(feed.format).schema(feed.schema).option("recursiveFileLookup", True)
    # Without this, open-source Spark silently skips a file that is a week older than the newest one.
    reader = reader.option("maxFileAge", "3650d")
    if feed.format == "csv":
        reader = reader.option("header", True).option("escape", '"').option("multiLine", True)
    rows = reader.load(str(landing / feed.name)).select(
        "*",
        F.col("_metadata.file_path").alias("source_file"),
        F.col("_metadata.file_modification_time").alias("file_time"),
        F.current_timestamp().alias("ingested_at"),
    )
    query = (
        rows.writeStream.format("delta")
        .option("checkpointLocation", str(warehouse / "checkpoints" / feed.name))
        .trigger(availableNow=True)
        .toTable(f"bronze.{feed.name}")
    )
    query.awaitTermination()


def _replace(rows: DataFrame, table: str) -> None:
    rows.write.format("delta").mode("overwrite").option("overwriteSchema", True).saveAsTable(table)


def refine(spark: SparkSession) -> None:
    """Silver: typed rows that follow the rules. All others go to a quarantine table."""
    lines = quality.checked(
        transforms.tariff_lines(spark.table(f"bronze.{TARIFF_LINES.name}")), quality.TARIFF_LINES
    )
    current = transforms.newest(quality.good(lines), ["line_id"], "file_time")
    _replace(current, "silver.tariff_lines")
    _replace(quality.bad(lines), "silver.tariff_lines_quarantine")
    _replace(spark.table("silver.tariff_lines").where("side = 'EU'"), "silver.tariff_lines_eu")
    _replace(transforms.staging_curve(spark.table("silver.tariff_lines_eu")), "silver.staging_curve")

    imports = quality.checked(transforms.imports(spark.table(f"bronze.{IMPORTS.name}")), quality.IMPORTS)
    keys = ["hs6", "partner", "year"]
    history.upsert_newest(
        transforms.newest(quality.good(imports), keys, "file_time"),
        "silver.eu_imports_hs6",
        keys,
        "file_time",
    )
    _replace(quality.bad(imports), "silver.eu_imports_hs6_quarantine")
    _replace(
        spark.table(f"bronze.{CHAPTERS.name}").select("chapter", "name", "sector").distinct(),
        "silver.hs_chapters",
    )


def refine_notes(spark: SparkSession) -> None:
    notes = quality.checked(transforms.notes(spark.table(f"bronze.{NOTES.name}")), quality.NOTES)
    history.upsert_newest(
        transforms.newest(quality.good(notes), ["id"], "file_time"), "silver.notes", ["id"], "file_time"
    )
    _replace(quality.bad(notes), "silver.notes_quarantine")


def refine_library(spark: SparkSession) -> None:
    """The official texts. A document that did not arrive completely stops the run."""
    checked = quality.checked(transforms.passages(spark.table(f"bronze.{PASSAGES.name}")), quality.PASSAGES)
    history.upsert_newest(
        transforms.newest(quality.good(checked), ["id"], "file_time"), "silver.passages", ["id"], "file_time"
    )
    _replace(quality.bad(checked), "silver.passages_quarantine")
    _replace(transforms.documents(spark.table(f"bronze.{DOCUMENTS.name}")), "silver.documents")
    check = transforms.library_check(spark.table("silver.passages"), spark.table("silver.documents"))
    incomplete = [
        row["document_id"] for row in quality.bad(quality.checked(check, quality.LIBRARY)).collect()
    ]
    if incomplete:
        raise ValueError(f"These documents did not arrive completely: {', '.join(sorted(incomplete))}")
    _replace(check, "silver.library_check")


def refine_events(spark: SparkSession) -> None:
    """Silver for the data of our own application."""
    events = quality.checked(transforms.answers(spark.table(f"bronze.{ANSWERS.name}")), quality.ANSWERS)
    # An event comes again when it is exported twice or gets a rating later, so the newest export wins.
    newest = transforms.newest(quality.good(events), ["event_id"], "exported_at")
    history.upsert_newest(newest, "silver.answers", ["event_id"], "exported_at")
    _replace(quality.bad(events), "silver.answers_quarantine")

    snapshots = transforms.exporters(spark.table(f"bronze.{EXPORTERS.name}"))
    columns = ["user_ref", "state", "sector", "locale", "is_active", "taken_on"]
    done = spark.table("silver.exporters").agg(F.max("__START_AT")).first()[0] if _exists(spark) else None
    days = [row[0] for row in snapshots.select("taken_on").distinct().orderBy("taken_on").collect()]
    for day in days:
        if done is None or day > done:
            snapshot = (
                snapshots.where(F.col("taken_on") == F.lit(day)).select(*columns).dropDuplicates(["user_ref"])
            )
            history.record_snapshot(snapshot, "silver.exporters", "user_ref", "taken_on")


def _exists(spark: SparkSession) -> bool:
    return bool(spark.catalog.tableExists("silver.exporters"))


def aggregate(spark: SparkSession) -> None:
    """Gold: the same SQL files that DuckDB runs for the published marts."""
    _replace(transforms.product_names(spark.table(f"bronze.{PRODUCT_NAMES.name}")), "gold.product_names")
    library = transforms.library(spark.table("silver.passages"), spark.table("silver.documents"))
    _replace(library, "gold.library")
    for table, sql in gold_statements():
        _replace(spark.sql(sql), f"gold.{table}")


def run(landing: Path, warehouse: Path) -> SparkSession:
    spark = session(warehouse)
    steps: list[tuple[str, Callable[[], None]]] = [
        (f"bronze {feed.name}", partial(ingest, spark, landing, warehouse, feed)) for feed in FEEDS
    ]
    steps += [
        ("silver tariffs and trade", partial(refine, spark)),
        ("silver notes", partial(refine_notes, spark)),
        ("silver official texts", partial(refine_library, spark)),
        ("silver application events", partial(refine_events, spark)),
        ("gold", partial(aggregate, spark)),
    ]
    for name, step in steps:
        started = time.perf_counter()
        step()
        log.info("%-28s %5.1f s", name, time.perf_counter() - started)
    return spark
