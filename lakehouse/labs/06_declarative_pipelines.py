# Databricks notebook source
# MAGIC %md
# MAGIC # 6. Declarative pipelines: say what, not how
# MAGIC
# MAGIC **You learn:** streaming tables and materialized views, expectations, AUTO CDC, the event log, and how to test a pipeline.
# MAGIC **Exam topics:** Data transformation, cleansing and quality; Debugging and deploying; Monitoring.
# MAGIC **Time:** about 90 minutes.
# MAGIC
# MAGIC In `src/niryat_lakehouse/open_source.py` we wrote everything ourselves: checkpoints, MERGE, the order of the steps. In `pipelines/` we only
# MAGIC declare the tables, and Lakeflow does the rest. Open both next to each other. It is the same lakehouse, and a test proves that both
# MAGIC give the same tables.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse import quality
from niryat_lakehouse.labs import practice
from pyspark.sql import DataFrame

practice(spark, "pipelines")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Three kinds of datasets
# MAGIC
# MAGIC | Kind | It is | Take it when |
# MAGIC |---|---|---|
# MAGIC | **Streaming table** | a table that reads every input row once | rows are only added: files, events |
# MAGIC | **Materialized view** | a stored query that is always right | joins, aggregates, everything whose input can change |
# MAGIC | **Temporary view** | a name for a step, not stored | a step that you use twice |
# MAGIC
# MAGIC ```python
# MAGIC from pyspark import pipelines as dp
# MAGIC
# MAGIC @dp.table(name="bronze.answers")                    # a streaming query makes a streaming table
# MAGIC def load():
# MAGIC     return spark.readStream.format("cloudFiles")...
# MAGIC
# MAGIC @dp.materialized_view(name="gold.opportunity")      # a normal query makes a materialized view
# MAGIC def opportunity():
# MAGIC     return spark.sql("SELECT ...")
# MAGIC ```
# MAGIC
# MAGIC The common mistake is a streaming table for a join with a table that changes later: old rows keep the old values. A materialized view
# MAGIC corrects them. Databricks tries to update it **incrementally**, and calculates everything again if that is cheaper or not possible.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Expectations: rules with a consequence
# MAGIC
# MAGIC | Decorator | A broken row | Use it for |
# MAGIC |---|---|---|
# MAGIC | `expect` | stays, and is counted | "I want to know" |
# MAGIC | `expect_or_drop` | is dropped, and counted | "do not let it in" |
# MAGIC | `expect_or_fail` | stops the update | "then something is really wrong" |
# MAGIC
# MAGIC Dropped rows are gone. So we keep them in a **quarantine table**, with the names of the broken rules. A person can look at them, and nothing is lost
# MAGIC silently. The rules are plain SQL text in `src/niryat_lakehouse/quality.py`, and both worlds use the same ones.

# COMMAND ----------

display(spark.table("answers").select("event_id", "outcome", "cost_usd").limit(3))
print(quality.ANSWERS)

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Exporters can soon upload their price list: `hs6`, `price_eur`, `unit`, `valid_from`. Write the rules:
# MAGIC
# MAGIC * `code_has_6_digits`
# MAGIC * `price_is_positive`
# MAGIC * `unit_is_known`: `kg`, `piece` or `pair`
# MAGIC * `not_too_old`: valid from 2026 on
# MAGIC
# MAGIC Think about NULL: a rule that gives NULL counts as broken here. Is that also true for `expect_or_drop`? Look it up.

# COMMAND ----------

# YOUR TURN 1
PRICES: dict[str, str] = {
    "code_has_6_digits": "TRUE",
}

# COMMAND ----------

# CHECK 1
prices = spark.sql("""
    SELECT * FROM VALUES
      ('610910', 4.2, 'piece', DATE'2026-05-01'),
      ('6109', 4.2, 'piece', DATE'2026-05-01'),
      ('610910', 0.0, 'piece', DATE'2026-05-01'),
      ('610910', NULL, 'kg', DATE'2026-05-01'),
      ('640399', 30.0, 'box', DATE'2025-12-31') AS v(hs6, price_eur, unit, valid_from)
""")
broken = [tuple(row["broken_rules"]) for row in quality.checked(prices, PRICES).collect()]
assert broken == [
    (),
    ("code_has_6_digits",),
    ("price_is_positive",),
    ("price_is_positive",),
    ("unit_is_known", "not_too_old"),
], broken
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## AUTO CDC: the MERGE that you do not write
# MAGIC
# MAGIC ```python
# MAGIC dp.create_streaming_table("silver.answers")
# MAGIC dp.create_auto_cdc_flow(
# MAGIC     target="silver.answers",
# MAGIC     source="answers_good",
# MAGIC     keys=["event_id"],
# MAGIC     sequence_by="exported_at",     # this decides what is newer, not the time of arrival
# MAGIC     stored_as_scd_type=1,          # 1: only the newest version, 2: the whole history
# MAGIC )
# MAGIC ```
# MAGIC
# MAGIC `create_auto_cdc_from_snapshot_flow` compares full snapshots, for sources that only send "everything, once a day". Our exporters come that way.
# MAGIC With type 2 every version gets `__START_AT` and `__END_AT`, and the current one has `__END_AT IS NULL`.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT user_ref, state, __START_AT, __END_AT
# MAGIC FROM exporters
# MAGIC QUALIFY COUNT(*) OVER (PARTITION BY user_ref) > 1
# MAGIC ORDER BY user_ref, __START_AT;

# COMMAND ----------

# MAGIC %md
# MAGIC ## The event log: what did the pipeline do?
# MAGIC
# MAGIC Every update writes events: which flows ran, how many rows, which expectations failed. Ours goes to the table `ops.pipeline_events`, and
# MAGIC `sql/check_quality.sql` reads it, so that the job can stop before bad numbers reach anybody.
# MAGIC
# MAGIC Here is a small copy with the same structure, so you can practise without a pipeline.

# COMMAND ----------

import json


def progress(
    update: str, minute: int, dataset: str, rules: dict[str, tuple[int, int]]
) -> tuple[str, str, str, str]:
    expectations = [
        {"name": name, "dataset": dataset, "passed_records": passed, "failed_records": failed}
        for name, (passed, failed) in rules.items()
    ]
    details = {"flow_progress": {"status": "RUNNING", "data_quality": {"expectations": expectations}}}
    return (f"2026-12-20 08:{minute:02}:00", update, "flow_progress", json.dumps(details))


events = [
    ("2026-12-20 08:00:00", "u1", "create_update", "{}"),
    progress("u1", 1, "answers", {"has_an_id": (100, 0), "cost_is_not_negative": (90, 10)}),
    ("2026-12-20 08:30:00", "u2", "create_update", "{}"),
    progress("u2", 31, "answers", {"has_an_id": (200, 0), "cost_is_not_negative": (198, 2)}),
    progress("u2", 32, "answers", {"has_an_id": (50, 0), "cost_is_not_negative": (49, 1)}),
    progress("u2", 33, "imports", {"value_is_positive": (1000, 0)}),
]
spark.createDataFrame(
    events, "timestamp STRING, update_id STRING, event_type STRING, details STRING"
).createOrReplaceTempView("event_log")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC For the **last** update only: how many rows broke each rule? Columns `dataset`, `rule`, `failed`, `failed_percent` (rounded to 2 digits), only rules
# MAGIC with failures.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC <code>PARSE_JSON(details):flow_progress.data_quality.expectations</code> goes into the JSON, and a cast to
# MAGIC <code>ARRAY&lt;STRUCT&lt;name STRING, dataset STRING, passed_records BIGINT, failed_records BIGINT&gt;&gt;</code> makes it a real array for
# MAGIC <code>EXPLODE</code>. One flow reports several times, so add the numbers up.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 2
broken_rules = """
SELECT 'answers' AS dataset, '?' AS rule, 0 AS failed, 0.0 AS failed_percent
"""

# COMMAND ----------

# CHECK 2
rows = [
    (row["dataset"], row["rule"], row["failed"], float(row["failed_percent"]))
    for row in spark.sql(broken_rules).collect()
]
assert rows == [("answers", "cost_is_not_negative", 3, 1.2)], rows
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Test a pipeline before you deploy it
# MAGIC
# MAGIC 1. **Functions:** all logic lives in `transforms.py` and `quality.py`. They take DataFrames and need no pipeline.
# MAGIC 2. **The real files:** `tests/lakeflow.py` is a small stand-in for the Lakeflow runtime. It runs `pipelines/*.py` and `*.sql` on open-source Spark and
# MAGIC    compares the result with the open-source run.
# MAGIC 3. **In the workspace:** `databricks bundle deploy`, then `databricks bundle run lakehouse --validate-only` checks names and types without data.
# MAGIC
# MAGIC ### Your turn 3
# MAGIC
# MAGIC Write a transformation for the price list of exercise 1 in the style of `transforms.py`: prices per kilogram for units of `kg`, and NULL for all
# MAGIC others, in the column `price_per_kg`. Add a column `currency` with the value `EUR`.

# COMMAND ----------


# YOUR TURN 3
def price_list(raw: DataFrame) -> DataFrame:
    return raw


# COMMAND ----------

# CHECK 3
result = {
    (row["unit"], row["price_per_kg"], row["currency"])
    for row in price_list(prices.where("price_eur > 1")).collect()
}
assert result == {("piece", None, "EUR"), ("box", None, "EUR")}
kilo = spark.sql("SELECT '090111' AS hs6, 7.5D AS price_eur, 'kg' AS unit")
assert price_list(kilo).first()["price_per_kg"] == 7.5
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Now for real
# MAGIC
# MAGIC 1. Add the feed `prices` to `tables.py`, the rules to `quality.py`, the function to `transforms.py`, and one call of `keep_newest` to
# MAGIC    `pipelines/silver.py`. Bronze needs no change. Why?
# MAGIC 2. Run the tests, deploy to your dev target, upload a file with one broken row, and find it in the quarantine table.
# MAGIC 3. Open the pipeline in the workspace: the graph, the event log, and the data quality tab of `prices`.
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. What does a **full refresh** do to a streaming table whose source files are already deleted?
# MAGIC 2. Triggered or continuous: what changes in cost and in delay?
# MAGIC 3. When would you still write a normal job with Structured Streaming instead of a pipeline?
