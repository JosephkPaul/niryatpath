# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 6. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
PRICES: dict[str, str] = {
    "code_has_6_digits": "hs6 RLIKE '^[0-9]{6}$'",
    "price_is_positive": "price_eur > 0",
    "unit_is_known": "unit IN ('kg', 'piece', 'pair')",
    "not_too_old": "valid_from >= DATE'2026-01-01'",
}

# COMMAND ----------

# SOLUTION 2
broken_rules = """
WITH last_update AS (
  SELECT MAX_BY(update_id, timestamp) AS update_id FROM event_log WHERE event_type = 'create_update'
),
rules AS (
  SELECT EXPLODE(
    CAST(
      PARSE_JSON(e.details):flow_progress.data_quality.expectations
      AS ARRAY<STRUCT<name STRING, dataset STRING, passed_records BIGINT, failed_records BIGINT>>
    )
  ) AS rule
  FROM event_log AS e
  INNER JOIN last_update AS u ON e.update_id = u.update_id
  WHERE e.event_type = 'flow_progress'
)
SELECT
  rule.dataset,
  rule.name AS rule,
  SUM(rule.failed_records) AS failed,
  ROUND(100 * SUM(rule.failed_records) / SUM(rule.failed_records + rule.passed_records), 2) AS failed_percent
FROM rules
GROUP BY rule.dataset, rule.name
HAVING SUM(rule.failed_records) > 0
"""

# COMMAND ----------


# SOLUTION 3
def price_list(raw: DataFrame) -> DataFrame:
    from pyspark.sql import functions as F

    return raw.withColumns(
        {"price_per_kg": F.when(F.col("unit") == "kg", F.col("price_eur")), "currency": F.lit("EUR")}
    )
