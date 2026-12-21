# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 7. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
calendar = """
WITH days AS (
  SELECT EXPLODE(SEQUENCE(DATE'2026-01-01', DATE'2026-12-31', INTERVAL 1 DAY)) AS day
)
SELECT
  CAST(DATE_FORMAT(day, 'yyyyMMdd') AS INT) AS date_key,
  day,
  DATE_FORMAT(day, 'MMMM') AS month_name,
  WEEKOFYEAR(day) AS iso_week,
  WEEKDAY(day) >= 5 AS is_weekend,
  CONCAT(YEAR(ADD_MONTHS(day, -3)), '-', LPAD((YEAR(ADD_MONTHS(day, -3)) + 1) % 100, 2, '0')) AS indian_financial_year
FROM days
"""

# COMMAND ----------

# SOLUTION 2
load_facts = """
INSERT OVERWRITE fact_answer
SELECT
  a.event_id,
  CAST(DATE_FORMAT(a.event_date, 'yyyyMMdd') AS INT),
  e.exporter_key,
  a.product_code,
  a.outcome,
  a.output_tokens,
  a.cost_usd
FROM answers AS a
INNER JOIN dim_exporter AS e
  ON a.user_ref = e.user_ref
  AND a.event_date >= e.valid_from
  AND (a.event_date < e.valid_to OR e.valid_to IS NULL)
"""

# COMMAND ----------

# SOLUTION 3
history_merge = """
MERGE INTO dim_exporter AS t
USING (
  SELECT user_ref AS match_ref, * FROM today
  UNION ALL
  SELECT NULL AS match_ref, n.*
  FROM today AS n
  INNER JOIN dim_exporter AS c
    ON n.user_ref = c.user_ref AND c.valid_to IS NULL
  WHERE STRUCT(n.state, n.sector) IS DISTINCT FROM STRUCT(c.state, c.sector)
) AS s
ON t.user_ref = s.match_ref AND t.valid_to IS NULL
WHEN MATCHED AND STRUCT(t.state, t.sector) IS DISTINCT FROM STRUCT(s.state, s.sector)
  THEN UPDATE SET valid_to = DATE'2026-12-20'
WHEN NOT MATCHED
  THEN INSERT (user_ref, state, sector, valid_from, valid_to)
  VALUES (s.user_ref, s.state, s.sector, DATE'2026-12-20', NULL)
"""
