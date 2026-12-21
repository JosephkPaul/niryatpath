# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 4. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
products_needed = """
WITH shares AS (
  SELECT
    chapter,
    SUM(yearly_saving_eur) OVER (
      PARTITION BY chapter ORDER BY yearly_saving_eur DESC, hs6 ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    ) / SUM(yearly_saving_eur) OVER (PARTITION BY chapter) AS share_before
  FROM opportunity
  WHERE yearly_saving_eur > 0
)
SELECT chapter, COUNT(*) AS products_needed
FROM shares
WHERE COALESCE(share_before, 0) < 0.8
GROUP BY chapter
"""

# COMMAND ----------

# SOLUTION 2
longest_streak = """
WITH years AS (
  SELECT hs6, year, value_eur > LAG(value_eur) OVER (PARTITION BY hs6 ORDER BY year) AS grew
  FROM imports
  WHERE partner = 'IN'
),
streaks AS (
  SELECT hs6, grew, COUNT_IF(NOT COALESCE(grew, FALSE)) OVER (PARTITION BY hs6 ORDER BY year) AS streak
  FROM years
),
lengths AS (
  SELECT hs6, streak, COUNT_IF(grew) AS years_of_growth
  FROM streaks
  GROUP BY hs6, streak
)
SELECT hs6, MAX(years_of_growth) AS longest_streak
FROM lengths
GROUP BY hs6
"""

# COMMAND ----------

# SOLUTION 3
steps = """
WITH RECURSIVE duties AS (
  SELECT 1 AS year, CAST(12 - 12 / 6 AS DOUBLE) AS duty
  UNION ALL
  SELECT year + 1, duty - 12 / 6 FROM duties WHERE year < 6
)
SELECT year, duty FROM duties
"""
