"""Slowly changing dimensions with MERGE, for Spark without Lakeflow. On Databricks, AUTO CDC does the same work."""

from __future__ import annotations

from collections.abc import Sequence

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F


def upsert_newest(rows: DataFrame, table: str, keys: Sequence[str], version: str) -> None:
    """Type 1: keep only the newest version of a row. Running it twice with the same rows changes nothing."""
    spark = rows.sparkSession
    if not spark.catalog.tableExists(table):
        rows.limit(0).write.format("delta").saveAsTable(table)
    same = " AND ".join(f"old.{key} <=> new.{key}" for key in keys)
    (
        DeltaTable.forName(spark, table)
        .alias("old")
        .merge(rows.alias("new"), same)
        .whenMatchedUpdateAll(f"new.{version} > old.{version}")
        .whenNotMatchedInsertAll()
        .execute()
    )


def record_snapshot(snapshot: DataFrame, table: str, key: str, taken_on: str) -> None:
    """Type 2: a new row for every change, and the old row gets an end date.

    ``snapshot`` holds all rows of one day. A key that is missing today was deleted, so its row ends too. The two date
    columns have the names that AUTO CDC gives them, so the same queries work on both.
    """
    spark: SparkSession = snapshot.sparkSession
    tracked = [name for name in snapshot.columns if name not in (key, taken_on)]
    prepared = snapshot.withColumn("_hash", F.xxhash64(*tracked)).cache()  # read four times below
    if not spark.catalog.tableExists(table):
        empty = prepared.limit(0).withColumn("__START_AT", F.col(taken_on))
        empty.withColumn("__END_AT", F.lit(None).cast("date")).drop(taken_on).write.format(
            "delta"
        ).saveAsTable(table)

    day = prepared.agg(F.max(taken_on)).first()
    if day is None or day[0] is None:
        return
    today = F.lit(day[0])
    current = spark.table(table).where("__END_AT IS NULL")
    changed = (
        prepared.alias("new")
        .join(current.alias("old"), key)
        .where("new._hash <> old._hash")
        .select("new.*", F.lit(None).cast("string").alias("_match"))
    )
    # A changed key appears twice: once with its key, which ends the old row, and once without, which adds the new row.
    staged = prepared.withColumn("_match", F.col(key).cast("string")).unionByName(changed)
    values = {name: f"new.{name}" for name in [key, *tracked, "_hash"]}
    (
        DeltaTable.forName(spark, table)
        .alias("old")
        .merge(staged.alias("new"), f"old.{key} = new._match AND old.__END_AT IS NULL")
        .whenMatchedUpdate("old._hash <> new._hash", {"__END_AT": today})
        .whenNotMatchedInsert(values=values | {"__START_AT": today, "__END_AT": "NULL"})
        .whenNotMatchedBySourceUpdate("old.__END_AT IS NULL", {"__END_AT": today})
        .execute()
    )
