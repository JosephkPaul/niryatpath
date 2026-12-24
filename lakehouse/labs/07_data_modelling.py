# Databricks notebook source
# MAGIC %md
# MAGIC # 7. Data modelling: facts, dimensions and history
# MAGIC
# MAGIC **You learn:** the grain of a fact table, surrogate keys, history of type 2, joins to the version that was valid, and metric views.
# MAGIC **Exam topics:** Data modelling, Data transformation.
# MAGIC **Time:** about 75 minutes.
# MAGIC
# MAGIC Bronze, silver and gold say **how clean** the data is. A star schema says **how to ask questions**. In the middle is a fact table with one row per event,
# MAGIC around it are dimensions with the words that people filter by.
# MAGIC
# MAGIC The first question is always the **grain**: what is one row? Here: one answer of the assistant.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

practice(spark, "modelling")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Dimensions
# MAGIC
# MAGIC A **surrogate key** is a number without meaning. The real key (`user_ref`) can appear several times in a dimension with history, so it cannot identify a
# MAGIC row. `GENERATED ALWAYS AS IDENTITY` makes unique numbers. They have gaps, and that is fine.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE TABLE dim_exporter (
# MAGIC   exporter_key BIGINT GENERATED ALWAYS AS IDENTITY,
# MAGIC   user_ref STRING NOT NULL,
# MAGIC   state STRING,
# MAGIC   sector STRING,
# MAGIC   valid_from DATE NOT NULL,
# MAGIC   valid_to DATE COMMENT 'NULL: this version is the current one'
# MAGIC ) USING delta;
# MAGIC INSERT INTO dim_exporter (user_ref, state, sector, valid_from, valid_to)
# MAGIC   SELECT user_ref, state, sector, __START_AT, __END_AT FROM exporters;

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Every model needs a calendar. Write a query that gives one row for **every** day of 2026 with the columns `date_key` (for example `20261221`), `day`,
# MAGIC `month_name` (`December`), `iso_week`, `is_weekend`, and `indian_financial_year` (`2026-27`, it starts on 1 April).
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC <code>EXPLODE(SEQUENCE(DATE'2026-01-01', DATE'2026-12-31', INTERVAL 1 DAY))</code> makes the days. Move a date three months back with
# MAGIC <code>ADD_MONTHS</code>, and its year is the first year of the financial year.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 1
calendar = """
SELECT 20260101 AS date_key, DATE'2026-01-01' AS day, 'January' AS month_name, 1 AS iso_week, FALSE AS is_weekend, '2025-26' AS indian_financial_year
"""

# COMMAND ----------

# CHECK 1
import datetime as dt

days = {row["day"]: row for row in spark.sql(calendar).collect()}
assert len(days) == 365
for day, row in days.items():
    start = day.year if day.month >= 4 else day.year - 1
    assert row["date_key"] == int(day.strftime("%Y%m%d")), day
    assert row["month_name"] == day.strftime("%B"), day
    assert row["iso_week"] == day.isocalendar().week, day
    assert row["is_weekend"] == (day.weekday() >= 5), day
    assert row["indian_financial_year"] == f"{start}-{(start + 1) % 100:02}", day
spark.sql(f"CREATE OR REPLACE TABLE dim_date USING delta AS {calendar}")
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Facts
# MAGIC
# MAGIC A fact table is long and narrow: keys and numbers. Numbers that you may add up (`cost_usd`, `output_tokens`) are the best ones. A share or an average does not
# MAGIC belong here, because nobody can add it up.
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC Fill `fact_answer` with one row per answer. The important part is `exporter_key`: it must point to the version of the exporter that was valid **on the day of
# MAGIC the answer**, not to the newest one. Otherwise a person who moves from Kerala to Gujarat takes all old questions along.
# MAGIC
# MAGIC `valid_to` is the first day on which the version is **no longer** valid.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE TABLE fact_answer (
# MAGIC   event_id STRING, date_key INT, exporter_key BIGINT, hs6 STRING, outcome STRING, output_tokens BIGINT, cost_usd DOUBLE
# MAGIC ) USING delta;

# COMMAND ----------

# YOUR TURN 2
load_facts = """
INSERT OVERWRITE fact_answer
SELECT event_id, CAST(DATE_FORMAT(event_date, 'yyyyMMdd') AS INT), NULL, product_code, outcome, output_tokens, cost_usd
FROM answers
"""

# COMMAND ----------

# CHECK 2
spark.sql(load_facts)
facts = spark.table("fact_answer")
assert facts.count() == spark.table("answers").count(), "exactly one row per answer"
versions: dict[str, list] = {}
for row in spark.table("dim_exporter").collect():
    versions.setdefault(row["user_ref"], []).append(row)
people = {row["event_id"]: (row["user_ref"], row["event_date"]) for row in spark.table("answers").collect()}
for fact in facts.select("event_id", "exporter_key").collect():
    user, day = people[fact["event_id"]]
    right = [
        v for v in versions[user] if v["valid_from"] <= day and (v["valid_to"] is None or day < v["valid_to"])
    ]
    assert [v["exporter_key"] for v in right] == [fact["exporter_key"]], (user, day)
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Now questions are short

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT e.state, d.iso_week, COUNT(*) AS answers, ROUND(SUM(f.cost_usd), 4) AS cost
# MAGIC FROM fact_answer AS f
# MAGIC INNER JOIN dim_exporter AS e ON f.exporter_key = e.exporter_key
# MAGIC INNER JOIN dim_date AS d ON f.date_key = d.date_key
# MAGIC GROUP BY ALL
# MAGIC ORDER BY answers DESC;

# COMMAND ----------

# MAGIC %md
# MAGIC ## History by hand
# MAGIC
# MAGIC AUTO CDC writes type 2 history for you (lab 6). Everybody should have written it once.
# MAGIC
# MAGIC ### Your turn 3
# MAGIC
# MAGIC On 2026-12-20 a new snapshot arrives (the view `today`). Change `dim_exporter` in **one MERGE**: close the old version of every person whose state or sector
# MAGIC changed, add the new version, and add new persons. A second run must change nothing.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC One MERGE cannot update and insert for the same source row. So the source needs the changed persons **twice**: once with the key (it closes the old row), and
# MAGIC once with NULL as the key (it never matches, so it is inserted). Build it with <code>UNION ALL</code>.
# MAGIC </details>

# COMMAND ----------

current = spark.table("dim_exporter").where("valid_to IS NULL").orderBy("user_ref")
moved, same = (row["user_ref"] for row in current.limit(2).collect())
row = current.where(f"user_ref = '{same}'").first()
spark.createDataFrame(
    [(moved, "Goa", "Seafood"), (same, row["state"], row["sector"]), ("new-person", "Kerala", "Spices")],
    "user_ref STRING, state STRING, sector STRING",
).createOrReplaceTempView("today")

# COMMAND ----------

# YOUR TURN 3
history_merge = """
SELECT 'MERGE INTO dim_exporter ...'
"""

# COMMAND ----------

# CHECK 3
before = spark.table("dim_exporter").count()
for _ in range(2):
    spark.sql(history_merge).collect()
    dimension = spark.table("dim_exporter")
    assert dimension.count() == before + 2, "one new version and one new person"
    old_and_new = dimension.where(f"user_ref = '{moved}'").orderBy("valid_from").collect()[-2:]
    assert old_and_new[0]["valid_to"] == old_and_new[1]["valid_from"] == dt.date(2026, 12, 20)
    assert (old_and_new[1]["state"], old_and_new[1]["valid_to"]) == ("Goa", None)
    assert dimension.where("user_ref = 'new-person' AND valid_to IS NULL").count() == 1
    assert dimension.where("valid_to IS NULL").groupBy("user_ref").count().where("count > 1").count() == 0
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Metric views: define a number once
# MAGIC
# MAGIC Three reports with three versions of "saving per product" are worse than none. A **metric view** (`sql/metrics.sql`) keeps the definition in the catalog. Every
# MAGIC query, dashboard and Genie room uses it, and `MEASURE()` calculates it right for any grouping, also for shares and averages.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS (run the job niryat-govern first, and use your own gold schema)
# MAGIC SELECT `Sector`, MEASURE(`Saving`) AS saving, MEASURE(`Weighted duty today`) AS duty
# MAGIC FROM gold.market_metrics
# MAGIC GROUP BY ALL
# MAGIC ORDER BY saving DESC;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. When is type 1 history (overwrite) the right choice?
# MAGIC 2. One wide table or a star: which one is faster to query on Delta, and which one is easier to keep right?
# MAGIC 3. An answer has two topics. How do you count answers per topic without counting the cost twice?
