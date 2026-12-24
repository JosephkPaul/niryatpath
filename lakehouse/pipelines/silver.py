"""Silver: typed rows that follow the rules, one current version of each, and the history where it matters."""

from __future__ import annotations

import datetime as dt

from niryat_lakehouse import quality, transforms
from niryat_lakehouse.settings import settings
from niryat_lakehouse.tables import (
    ANSWERS,
    CHAPTERS,
    DOCUMENTS,
    EXPORTERS,
    IMPORTS,
    NOTES,
    PASSAGES,
    TARIFF_LINES,
    Feed,
)
from pyspark import pipelines as dp
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

here = settings(spark)
SILVER = {"quality": "silver", "delta.enableChangeDataFeed": "true"}
FROM_THE_FILE = ["_rescued_data", "source_file", "ingested_at"]


def keep_newest(
    feed: Feed, target: str, typed, rules: quality.Rules, keys: list[str], order: str, comment: str
) -> None:
    """Typed rows -> rules -> the newest version of each key. Rows that break a rule go to a quarantine table."""
    checked, good, table = f"{target}_checked", f"{target}_good", here.table("silver", target)

    @dp.temporary_view(name=checked)
    def check() -> DataFrame:
        return quality.checked(typed(spark.readStream.table(here.table("bronze", feed.name))), rules)

    @dp.table(
        name=here.table("silver", f"{target}_quarantine"),
        comment=f"Rows of {feed.name} that break a rule, with the names of the rules.",
        table_properties={"quality": "quarantine"},
    )
    def quarantine() -> DataFrame:
        return quality.bad(spark.readStream.table(checked))

    # Dropped before the merge: a broken new version must not replace a good old one. The event log counts the rows.
    @dp.temporary_view(name=good)
    @dp.expect_all_or_drop(dict(rules))
    def keep() -> DataFrame:
        return spark.readStream.table(checked)

    dp.create_streaming_table(name=table, comment=comment, table_properties=SILVER, cluster_by=keys[:4])
    dp.create_auto_cdc_flow(
        target=table,
        source=good,
        keys=keys,
        sequence_by=F.col(order),
        except_column_list=[*FROM_THE_FILE, quality.BROKEN],
        stored_as_scd_type=1,
    )


keep_newest(
    TARIFF_LINES,
    "tariff_lines",
    transforms.tariff_lines,
    quality.TARIFF_LINES,
    ["line_id"],
    "file_time",
    "Tariff lines of both sides with duty today, staging category and GSP rate.",
)
keep_newest(
    IMPORTS,
    "eu_imports_hs6",
    transforms.imports,
    quality.IMPORTS,
    ["hs6", "partner", "year"],
    "file_time",
    "EU imports per product, supplier and year. Eurostat corrects old years, and the newest file wins.",
)
keep_newest(
    ANSWERS,
    "answers",
    transforms.answers,
    quality.ANSWERS,
    ["event_id"],
    "exported_at",
    "Answers of the assistant, once each, with ratings that arrive later.",
)
keep_newest(
    NOTES,
    "notes",
    transforms.notes,
    quality.NOTES,
    ["id"],
    "file_time",
    "Passages of the curated notes. The search index reads the changes of this table.",
)
keep_newest(
    PASSAGES,
    "passages",
    transforms.passages,
    quality.PASSAGES,
    ["id"],
    "file_time",
    "Articles and parts of annexes of the official documents, also of older versions. The search index reads its changes. People read gold.library.",
)


@dp.materialized_view(
    name=here.table("silver", "documents"),
    comment=DOCUMENTS.comment,
    table_properties={"quality": "silver"},
)
def documents() -> DataFrame:
    return transforms.documents(spark.read.table(here.table("bronze", DOCUMENTS.name)))


@dp.materialized_view(
    name=here.table("silver", "library_check"),
    comment="Did every document arrive with all its articles and annexes? If not, the update fails.",
    table_properties={"quality": "silver"},
)
@dp.expect_all_or_fail(dict(quality.LIBRARY))
def library_check() -> DataFrame:
    return transforms.library_check(
        spark.read.table(here.table("silver", "passages")),
        spark.read.table(here.table("silver", "documents")),
    )


@dp.materialized_view(
    name=here.table("silver", "tariff_lines_eu"),
    comment="The EU side: what an Indian product pays in the EU.",
    table_properties={"quality": "silver"},
)
def tariff_lines_eu() -> DataFrame:
    return spark.read.table(here.table("silver", "tariff_lines")).where("side = 'EU'")


@dp.materialized_view(
    name=here.table("silver", "staging_curve"),
    comment="Which part of the duty is left in each year of the agreement, as an exact fraction.",
    table_properties={"quality": "silver"},
)
def staging_curve() -> DataFrame:
    return transforms.staging_curve(spark.read.table(here.table("silver", "tariff_lines_eu")))


@dp.materialized_view(name=here.table("silver", "hs_chapters"), comment=CHAPTERS.comment)
def hs_chapters() -> DataFrame:
    return (
        spark.read.table(here.table("bronze", CHAPTERS.name)).select("chapter", "name", "sector").distinct()
    )


def next_snapshot(done: dt.date | None) -> tuple[DataFrame, dt.date] | None:
    """The oldest day that is not in the history yet. The pipeline calls this again until it returns None.

    It reads the files and not the bronze table: Lakeflow calls it for the first time before any table exists.
    """
    files = spark.read.format(EXPORTERS.format).schema(EXPORTERS.schema).option("recursiveFileLookup", True)
    days = transforms.exporters(files.load(f"{here.landing}/{EXPORTERS.name}"))
    if done is not None:
        days = days.where(F.col("taken_on") > F.lit(done))
    first = days.agg(F.min("taken_on")).first()
    if first is None or first[0] is None:
        return None
    columns = ["user_ref", "state", "sector", "locale", "is_active"]
    return days.where(F.col("taken_on") == F.lit(first[0])).select(*columns).dropDuplicates(
        ["user_ref"]
    ), first[0]


dp.create_streaming_table(
    name=here.table("silver", "exporters"),
    comment="Every version of an account's state, sector and language (history of type 2).",
    table_properties={"quality": "silver"},
)
dp.create_auto_cdc_from_snapshot_flow(
    target=here.table("silver", "exporters"), source=next_snapshot, keys=["user_ref"], stored_as_scd_type=2
)
