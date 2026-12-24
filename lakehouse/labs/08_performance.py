# Databricks notebook source
# MAGIC %md
# MAGIC # 8. Performance: read less, move less, write well
# MAGIC
# MAGIC **You learn:** to read a query plan, data skipping, joins, skew, and small files.
# MAGIC **Exam topics:** Cost and performance optimisation, Debugging.
# MAGIC **Time:** about 75 minutes.
# MAGIC
# MAGIC Almost every slow query has one of four reasons. It **reads** too much, it **moves** too much (a shuffle), one task gets **most of the rows** (skew), or it
# MAGIC leaves the fast engine (Python row by row). Measure first. Then change one thing.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

practice(spark, "performance")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Read the plan from the bottom up
# MAGIC
# MAGIC * `FileScan`: which columns (`ReadSchema`) and which filters (`PushedFilters`) go down to the files?
# MAGIC * `Exchange`: a shuffle. All rows travel through the network.
# MAGIC * `BroadcastHashJoin` is good for a small table, `SortMergeJoin` for two big ones.
# MAGIC * `BatchEvalPython` or `ArrowEvalPython`: rows leave the engine for Python.
# MAGIC
# MAGIC On Databricks, open the **query profile**. It shows the time, the rows and the bytes of every step, and how many files were skipped.

# COMMAND ----------


def plan(rows: DataFrame) -> str:
    """The physical plan as text."""
    import contextlib
    import io

    text = io.StringIO()
    with contextlib.redirect_stdout(text):
        rows.explain("formatted")
    return text.getvalue()


totals = spark.table("imports").where("year = 2025").groupBy("partner").agg(F.sum("value_eur").alias("total"))
print(plan(totals)[:2500])

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC A colleague wrote this function. It is right, but slow: Python for every row, and the filter comes after the join. Write a version with the same
# MAGIC result, without any Python step in the plan.

# COMMAND ----------


@F.udf("string")
def group_of(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 1e8:
        return "large"
    return "medium" if value >= 1e6 else "small"


def slow_report() -> DataFrame:
    joined = spark.table("imports").join(spark.table("opportunity").select("hs6", "chapter"), "hs6")
    labelled = joined.withColumn("size", group_of("value_eur"))
    return labelled.where("year = 2025 AND partner = 'IN'").groupBy("chapter", "size").count()


# COMMAND ----------


# YOUR TURN 1
def fast_report() -> DataFrame:
    return slow_report()


# COMMAND ----------

# CHECK 1
from pyspark.testing import assertDataFrameEqual

assert "EvalPython" not in plan(fast_report()), "there is still a Python step in the plan"
assertDataFrameEqual(fast_report(), slow_report())
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data skipping
# MAGIC
# MAGIC Delta stores the smallest and the largest value of the first 32 columns for every file. A filter on `hs6` can skip a file if the code cannot be in it. That only
# MAGIC works if similar codes are in the same file. Compare two tables with the same rows.

# COMMAND ----------

rows = spark.table("imports").select("hs6", "partner", "year", "value_eur")
rows.repartition(16).write.format("delta").saveAsTable("mixed")
rows.repartitionByRange(16, "hs6").write.format("delta").saveAsTable("sorted")


def files_read(table: str, condition: str) -> int:
    """In how many files are the rows? Data skipping can at best leave exactly these."""
    return spark.table(table).where(condition).select("_metadata.file_path").distinct().count()


for table in ("mixed", "sorted"):
    print(table, "→ the rows of one product are in", files_read(table, "hs6 = '610910'"), "files")

# COMMAND ----------

# MAGIC %md
# MAGIC `CLUSTER BY` does this for you, and keeps doing it. Good columns are those that people filter and join by, at most four. Do not partition tables below about
# MAGIC 1 TB: partitions by a column with many values make thousands of tiny files.
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC Most questions ask for **one supplier and one year**. Create the table `for_suppliers` from `rows` so that the rows of `partner = 'IN' AND year = 2025` are in at
# MAGIC most 2 of its files. The table must have at least 8 files, so "everything in one file" does not count.

# COMMAND ----------

# YOUR TURN 2
spark.sql("DROP TABLE IF EXISTS for_suppliers")
rows.repartition(16).write.format("delta").saveAsTable("for_suppliers")

# COMMAND ----------

# CHECK 2
assert spark.sql("DESCRIBE DETAIL for_suppliers").first()["numFiles"] >= 8
assert spark.table("for_suppliers").count() == rows.count()
assert files_read("for_suppliers", "partner = 'IN' AND year = 2025") <= 2
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Joins and shuffles
# MAGIC
# MAGIC A sort-merge join shuffles both sides. If one side is small (10 MB by default, and you can raise it), Spark sends it to every worker and the big side stays
# MAGIC where it is. **AQE** (adaptive query execution) looks at real sizes while the query runs: it changes the join, merges small partitions, and splits very large ones.

# COMMAND ----------

big, small = spark.table("sorted"), spark.table("chapters").select("chapter", "sector")
joined = big.join(F.broadcast(small), F.substring("hs6", 1, 2) == F.col("chapter"))
print("Broadcast" if "BroadcastHashJoin" in plan(joined) else "Shuffle on both sides")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Skew: one task does all the work
# MAGIC
# MAGIC If 90 % of the rows have the same key, one task gets 90 % of the work and the others wait. AQE splits such partitions for joins. For other operations you can
# MAGIC **salt** the key: add a random number, aggregate per key and number, and then aggregate again.

# COMMAND ----------

skewed = spark.range(200_000).select(
    F.when(F.col("id") % 10 < 9, F.lit("EU")).otherwise(F.concat(F.lit("p"), F.col("id") % 97)).alias("key"),
    F.lit(1).alias("n"),
)


def largest_part(rows: DataFrame, *keys: str) -> float:
    """The share of rows in the fullest of 16 partitions, if we shuffle by these keys."""
    sizes = rows.repartition(16, *keys).groupBy(F.spark_partition_id()).count()
    return sizes.agg(F.max("count")).first()[0] / rows.count()


print(f"One task gets {largest_part(skewed, 'key'):.0%} of all rows")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 3
# MAGIC
# MAGIC Write the function `salted`. It adds a column `salt` so that a shuffle by `key` and `salt` puts at most 25 % of the rows into one partition. Then write `count_per_key`,
# MAGIC which counts in two steps: per `key` and `salt`, and then per `key`.

# COMMAND ----------


# YOUR TURN 3
def salted(rows: DataFrame) -> DataFrame:
    return rows.withColumn("salt", F.lit(0))


def count_per_key(rows: DataFrame) -> DataFrame:
    return rows.groupBy("key").agg(F.sum("n").alias("total"))


# COMMAND ----------

# CHECK 3
assert largest_part(salted(skewed), "key", "salt") <= 0.25
expected = skewed.groupBy("key").agg(F.sum("n").alias("total"))
assertDataFrameEqual(count_per_key(skewed), expected)
assert plan(count_per_key(skewed)).count("HashAggregate") > plan(expected).count("HashAggregate"), (
    "count in two steps"
)
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Small files
# MAGIC
# MAGIC A thousand files of 10 KB are slower than one file of 10 MB, because every file has to be opened. Streams that write every minute make many of them. `OPTIMIZE` puts them
# MAGIC together. On Databricks, optimized writes and predictive optimization do this for managed tables.

# COMMAND ----------

rows.limit(20_000).repartition(60).write.format("delta").saveAsTable("tiny_files")
before = spark.sql("DESCRIBE DETAIL tiny_files").first()["numFiles"]
spark.sql("OPTIMIZE tiny_files")
print(before, "files →", spark.sql("DESCRIBE DETAIL tiny_files").first()["numFiles"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Cost is performance times price
# MAGIC
# MAGIC * **Serverless** starts in seconds, and you pay only while it works. In a job, choose the performance target `STANDARD`: it starts a few minutes later and costs less.
# MAGIC   Our refresh job does that.
# MAGIC * **Photon** makes SQL and joins faster, but not Python functions.
# MAGIC * A **warehouse** stops after some idle minutes. Set that time low.
# MAGIC * The cheapest query is the one that does not run: a materialized view, or the result cache.
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. "Spill to disk" appears in the query profile. What happened, and what can you do?
# MAGIC 2. Why can `cache()` make a job slower?
# MAGIC 3. A query is slow only on Mondays. Where do you look first?
