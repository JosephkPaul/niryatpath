# Databricks notebook source
# MAGIC %md
# MAGIC # 11. Monitoring and cost: numbers about the numbers
# MAGIC
# MAGIC **You learn:** system tables, a cost query that joins prices by time, alerts, budgets, and how to notice strange data.
# MAGIC **Exam topics:** Monitoring and alerting, Cost and performance optimisation.
# MAGIC **Time:** about 60 minutes.
# MAGIC
# MAGIC Databricks writes down everything it does in the catalog `system`: `billing.usage`, `lakeflow.job_run_timeline`, `query.history`, `access.audit`. So you can answer "what did it cost, and
# MAGIC why?" with SQL.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

practice(spark, "monitoring")

# COMMAND ----------

# MAGIC %md
# MAGIC Here is a small copy of the two billing tables with invented numbers, so you can practise without a bill. A **DBU** is a unit of work. Its price depends on the product (`sku_name`),
# MAGIC and prices change over time.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMPORARY VIEW usage AS SELECT
# MAGIC   TO_DATE(day) AS usage_date, TO_TIMESTAMP(day) AS usage_start_time, sku_name, DOUBLE(dbu) AS usage_quantity, MAP('project', project) AS custom_tags, job
# MAGIC FROM VALUES
# MAGIC   ('2026-12-01', 'JOBS_SERVERLESS', 10, 'niryatpath', 'niryat-refresh'),
# MAGIC   ('2026-12-02', 'JOBS_SERVERLESS', 12, 'niryatpath', 'niryat-refresh'),
# MAGIC   ('2026-12-03', 'SQL_SERVERLESS', 4, 'niryatpath', NULL),
# MAGIC   ('2026-12-03', 'JOBS_SERVERLESS', 90, 'niryatpath', 'niryat-refresh'),
# MAGIC   ('2026-12-04', 'JOBS_SERVERLESS', 11, 'other', 'another-job'),
# MAGIC   ('2026-12-04', 'JOBS_SERVERLESS', 9, 'niryatpath', 'niryat-refresh') AS v(day, sku_name, dbu, project, job);
# MAGIC CREATE OR REPLACE TEMPORARY VIEW list_prices AS SELECT
# MAGIC   sku_name, DOUBLE(price) AS price, TO_TIMESTAMP(starts) AS price_start_time, TO_TIMESTAMP(ends) AS price_end_time
# MAGIC FROM VALUES
# MAGIC   ('JOBS_SERVERLESS', 0.50, '2026-01-01', '2026-12-03'),
# MAGIC   ('JOBS_SERVERLESS', 0.40, '2026-12-03', NULL),
# MAGIC   ('SQL_SERVERLESS', 0.70, '2026-01-01', NULL) AS v(sku_name, price, starts, ends);

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC What did the project `niryatpath` cost per day? Columns `usage_date`, `usd` (rounded to cents) and `usd_so_far` (the running total). Every row of usage must find exactly **one** price: the one
# MAGIC that was valid at that time.

# COMMAND ----------

# YOUR TURN 1
cost_per_day = """
SELECT usage_date, 0.0 AS usd, 0.0 AS usd_so_far FROM usage GROUP BY usage_date
"""

# COMMAND ----------

# CHECK 1
rows = [
    (str(row["usage_date"]), float(row["usd"]), float(row["usd_so_far"]))
    for row in spark.sql(cost_per_day).collect()
]
assert sorted(rows) == [
    ("2026-12-01", 5.0, 5.0),
    ("2026-12-02", 6.0, 11.0),
    ("2026-12-03", 38.8, 49.8),
    ("2026-12-04", 3.6, 53.4),
], sorted(rows)
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC The real query is in `sql/costs.sql`. The real tables need a tag on every resource: all our jobs, pipelines and warehouses have `project: niryatpath`.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC SELECT usage_date, billing_origin_product, ROUND(SUM(usage_quantity), 2) AS dbu
# MAGIC FROM system.billing.usage
# MAGIC WHERE custom_tags['project'] = 'niryatpath'
# MAGIC GROUP BY ALL
# MAGIC ORDER BY usage_date DESC;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Notice what is strange
# MAGIC
# MAGIC On 3 December the refresh used 90 DBU instead of about 10. A fixed limit ("more than 50") finds this one, but it needs a new number for every job. Better: compare a day with **its own** past.
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC Find days on which a job used more than **three times the median of its other days**. Columns `job`, `usage_date`, `usage_quantity`.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC The median ignores a single extreme value, and the average does not. Join the table with itself: same job, other day. Then group and use <code>MEDIAN</code>.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 2
strange_days = """
SELECT job, usage_date, usage_quantity FROM usage
"""

# COMMAND ----------

# CHECK 2
rows = [
    (row["job"], str(row["usage_date"]), row["usage_quantity"]) for row in spark.sql(strange_days).collect()
]
assert rows == [("niryat-refresh", "2026-12-03", 90.0)], rows
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Alerts, budgets, and data that changes slowly
# MAGIC
# MAGIC * An **alert** (`resources/analytics.yml`) is a query with a limit and a list of people. Ours watches the cost of 7 days.
# MAGIC * A **budget** in the account console watches the bill and sends an email. It does not stop anything.
# MAGIC * **Data profiling** of Unity Catalog calculates statistics of a table over time. You see when the share of NULLs grows slowly, which no rule would catch.
# MAGIC * **Freshness**: the worst failure is silent. "No new files for 3 days" needs an alert too.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC SELECT j.name, r.result_state, COUNT(*) AS runs, ROUND(AVG(TIMESTAMPDIFF(SECOND, r.period_start_time, r.period_end_time))) AS seconds
# MAGIC FROM system.lakeflow.job_run_timeline AS r
# MAGIC INNER JOIN (SELECT * FROM system.lakeflow.jobs QUALIFY ROW_NUMBER() OVER (PARTITION BY job_id ORDER BY change_time DESC) = 1) AS j
# MAGIC   ON r.job_id = j.job_id
# MAGIC WHERE r.period_start_time >= CURRENT_DATE() - INTERVAL 7 DAYS AND r.result_state IS NOT NULL
# MAGIC GROUP BY ALL
# MAGIC ORDER BY runs DESC;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. An alert that fires every day is worse than no alert. Why, and what do you change?
# MAGIC 2. Which three numbers would you show on one screen for this lakehouse?
# MAGIC 3. Why is `system.lakeflow.jobs` read with `QUALIFY ROW_NUMBER()`? (Think of lab 7.)
