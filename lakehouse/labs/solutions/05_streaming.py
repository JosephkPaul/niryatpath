# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 5. Try first, then compare.

# COMMAND ----------


# SOLUTION 1
def without_duplicates(events: DataFrame) -> DataFrame:
    return events.withWatermark("clicked_at", "1 hour").dropDuplicatesWithinWatermark(["id"])


# COMMAND ----------


# SOLUTION 2
def upsert(batch: DataFrame, batch_id: int) -> None:
    changes = batch.groupBy("person").agg(
        F.count("*").alias("clicks"), F.max("clicked_at").alias("last_click")
    )
    changes.createOrReplaceTempView("changes")
    batch.sparkSession.sql(f"""
        MERGE INTO clicks_per_person AS t
        USING changes AS s
        ON t.person = s.person
        WHEN MATCHED AND t.last_batch < {batch_id} THEN UPDATE SET
          clicks = t.clicks + s.clicks,
          last_click = GREATEST(t.last_click, s.last_click),
          last_batch = {batch_id}
        WHEN NOT MATCHED THEN INSERT (person, clicks, last_click, last_batch)
          VALUES (s.person, s.clicks, s.last_click, {batch_id})
    """)
