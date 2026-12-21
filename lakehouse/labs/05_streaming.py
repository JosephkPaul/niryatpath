# Databricks notebook source
# MAGIC %md
# MAGIC # 5. Structured Streaming: a table that never ends
# MAGIC
# MAGIC **You learn:** checkpoints, triggers, late data, watermarks, and MERGE from a stream.
# MAGIC **Exam topics:** Developing code for data processing, Data ingestion, Debugging.
# MAGIC **Time:** about 75 minutes.
# MAGIC
# MAGIC A stream is a query on a table that keeps growing. You write almost the same code as for a normal table, and Spark works out what changes when new
# MAGIC rows arrive. The hard parts are not in the code. They are in three questions: What was already done? How late may data come? What if a step
# MAGIC runs twice?

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

import tempfile
from uuid import uuid4

from niryat_lakehouse.labs import practice
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

schema = practice(spark, "streaming")

# COMMAND ----------

# MAGIC %md
# MAGIC A place for the checkpoints: a volume on Databricks, or a temporary folder on your own computer.

# COMMAND ----------

try:
    spark.sql("CREATE VOLUME IF NOT EXISTS checkpoints")
    CHECKPOINTS = f"/Volumes/{spark.sql('SELECT current_catalog()').first()[0]}/{schema}/checkpoints"
except Exception:  # open-source Spark has no volumes
    CHECKPOINTS = tempfile.mkdtemp()

spark.sql("CREATE TABLE clicks (id STRING, person STRING, topic STRING, clicked_at TIMESTAMP) USING delta")


def click(*rows: tuple[str, str, str, str]) -> None:
    """New events arrive."""
    new = spark.createDataFrame(list(rows), "id STRING, person STRING, topic STRING, clicked_at STRING")
    new.withColumn("clicked_at", F.to_timestamp("clicked_at")).write.mode("append").saveAsTable("clicks")


def run(rows: DataFrame, table: str, mode: str = "append") -> int:
    """Processes everything that is new, stops, and returns the number of rows that were read."""
    query = (
        rows.writeStream.option("checkpointLocation", f"{CHECKPOINTS}/{table}")
        .outputMode(mode)
        .trigger(availableNow=True)
        .toTable(table)
    )
    query.awaitTermination()
    return sum(step["numInputRows"] for step in query.recentProgress)


# COMMAND ----------

# MAGIC %md
# MAGIC ## The checkpoint is the memory
# MAGIC
# MAGIC The first run reads two rows. The second one reads nothing, because the checkpoint knows how far the stream came. A new event is read
# MAGIC once. If you delete the checkpoint, everything is processed again.

# COMMAND ----------

click(("1", "x", "duty", "2026-12-01 10:05:00"), ("2", "y", "origin", "2026-12-01 10:20:00"))
print(run(spark.readStream.table("clicks"), "copy_of_clicks"), "rows")
print(run(spark.readStream.table("clicks"), "copy_of_clicks"), "rows")
click(("3", "x", "duty", "2026-12-01 11:10:00"))
print(run(spark.readStream.table("clicks"), "copy_of_clicks"), "row")

# COMMAND ----------

# MAGIC %md
# MAGIC | Trigger | Behaviour | Cost |
# MAGIC |---|---|---|
# MAGIC | `availableNow=True` | everything new, in several batches, then stop | minutes per day |
# MAGIC | `processingTime="1 minute"` | a batch per minute, for ever | a cluster all day |
# MAGIC | `realTime="5 minutes"` | answers within milliseconds | a cluster all day |
# MAGIC | none | batch after batch without a pause | a cluster all day |
# MAGIC
# MAGIC Most "real-time" wishes are fine with a few minutes of delay. Ask what a delay really costs before you pay for a cluster that never sleeps.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Watermarks: how long do we wait?
# MAGIC
# MAGIC To count events per hour, Spark must remember open hours. It cannot remember them for ever. `withWatermark("clicked_at", "2 hours")` says:
# MAGIC "when I have seen an event from 15:00, nothing from before 13:00 will come". Then Spark closes old hours, writes them, and forgets them.
# MAGIC Events that are later than that are dropped **silently**, so watch the number `numRowsDroppedByWatermark`.

# COMMAND ----------


def per_hour(events: DataFrame) -> DataFrame:
    return (
        events.withWatermark("clicked_at", "2 hours")
        .groupBy(F.window("clicked_at", "1 hour").alias("hour"))
        .count()
        .selectExpr("hour.start AS hour", "count")
    )


run(per_hour(spark.readStream.table("clicks")), "clicks_per_hour")
print(
    "Closed hours:",
    spark.table("clicks_per_hour").count(),
    "(the watermark is at 09:10, so 10:00 is still open)",
)
click(("4", "x", "duty", "2026-12-01 14:00:00"))
run(per_hour(spark.readStream.table("clicks")), "clicks_per_hour")
display(spark.table("clicks_per_hour").orderBy("hour"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC The app sometimes sends the same event twice, at most one hour apart. Write a function that keeps each `id` once **in a stream**, without
# MAGIC remembering all ids for ever.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC <code>dropDuplicates(["id"])</code> alone remembers every id until the end of time. There is a version that forgets them after the watermark.
# MAGIC </details>

# COMMAND ----------


# YOUR TURN 1
def without_duplicates(events: DataFrame) -> DataFrame:
    return events


# COMMAND ----------

# CHECK 1
click(("5", "z", "duty", "2026-12-01 14:10:00"), ("5", "z", "duty", "2026-12-01 14:10:00"))
spark.sql("DROP TABLE IF EXISTS unique_clicks")
query = (
    without_duplicates(spark.readStream.table("clicks"))
    .writeStream.option("checkpointLocation", f"{CHECKPOINTS}/unique_{uuid4().hex}")
    .trigger(availableNow=True)
    .toTable("unique_clicks")
)
query.awaitTermination()
assert spark.table("unique_clicks").count() == 5, "every id once"
# The progress of a stream tells a lot: rows per second, the size of the state, and the watermark.
assert "watermark" in query.lastProgress["eventTime"], "without a watermark the state grows for ever"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## MERGE from a stream
# MAGIC
# MAGIC A stream can append to a table. To **update** rows, `foreachBatch` gives you every small batch as a normal DataFrame. There you can use MERGE.
# MAGIC
# MAGIC One warning: `foreachBatch` promises **at least once**. If the job dies after your MERGE but before the checkpoint is written, the
# MAGIC same batch comes again with the same `batch_id`. So the function must be idempotent: doing it twice has the same effect as doing it once.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE TABLE clicks_per_person (person STRING, clicks BIGINT, last_click TIMESTAMP, last_batch BIGINT) USING delta;

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC Write `upsert(batch, batch_id)`. It adds the clicks of the batch to the table `clicks_per_person` and keeps the time of the last click. A repeated batch
# MAGIC must not count twice.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC The column <code>last_batch</code> remembers which batch changed the row last. Update a row only if the batch is newer. Inside the function,
# MAGIC take the session from the batch: <code>batch.sparkSession</code>. A temporary view of the batch belongs to that session.
# MAGIC </details>

# COMMAND ----------


# YOUR TURN 2
def upsert(batch: DataFrame, batch_id: int) -> None: ...


# COMMAND ----------

# CHECK 2
spark.sql("DELETE FROM clicks_per_person")
one = spark.createDataFrame(
    [("x", "2026-12-01 10:00:00"), ("x", "2026-12-01 09:00:00"), ("y", "2026-12-01 08:00:00")],
    "person STRING, at STRING",
)
two = spark.createDataFrame(
    [("x", "2026-12-01 07:00:00"), ("w", "2026-12-01 12:00:00")], "person STRING, at STRING"
)
one, two = (rows.selectExpr("person", "TIMESTAMP(at) AS clicked_at") for rows in (one, two))
for batch, number in ((one, 0), (one, 0), (two, 1), (two, 1)):  # every batch comes twice
    upsert(batch, number)
result = {
    row["person"]: (row["clicks"], str(row["last_click"]))
    for row in spark.table("clicks_per_person").collect()
}
assert result == {
    "x": (3, "2026-12-01 10:00:00"),
    "y": (1, "2026-12-01 08:00:00"),
    "w": (1, "2026-12-01 12:00:00"),
}, result
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC Now the real stream with your function:

# COMMAND ----------

spark.sql("DELETE FROM clicks_per_person")
(
    spark.readStream.table("clicks")
    .writeStream.foreachBatch(upsert)
    .option("checkpointLocation", f"{CHECKPOINTS}/upsert")
    .trigger(availableNow=True)
    .start()
    .awaitTermination()
)
display(spark.table("clicks_per_person"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## What our pipeline does instead
# MAGIC
# MAGIC `pipelines/silver.py` has no `foreachBatch` at all. **AUTO CDC** does the same work: you name the keys and the column that gives the order, and it handles
# MAGIC duplicates, late rows and deletes. Know how to write the MERGE, and then let the platform do it.
# MAGIC
# MAGIC ## Look further
# MAGIC
# MAGIC * **Stateful processing:** `transformWithState` keeps your own state per key, with timers. Example: "tell me when an exporter asked three times about the
# MAGIC   same product and never got an answer".
# MAGIC * **Stream and table:** a join of a stream with a normal table reads the table again for every batch. So new product names work without a restart.
# MAGIC * **Stream and stream:** both sides need a watermark, and the join condition needs a time range.
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. Which changes to a streaming query need a new checkpoint?
# MAGIC 2. `append`, `update`, `complete`: which output mode fits a count per hour with a watermark?
# MAGIC 3. The source table had an `UPDATE`, and the stream stops with an error. Why, and what are the ways out?
