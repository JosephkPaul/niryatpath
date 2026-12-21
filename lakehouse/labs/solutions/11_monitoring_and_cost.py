# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 11. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
cost_per_day = """
SELECT
  u.usage_date,
  ROUND(SUM(u.usage_quantity * p.price), 2) AS usd,
  ROUND(SUM(SUM(u.usage_quantity * p.price)) OVER (ORDER BY u.usage_date), 2) AS usd_so_far
FROM usage AS u
INNER JOIN list_prices AS p
  ON u.sku_name = p.sku_name
  AND u.usage_start_time >= p.price_start_time
  AND (u.usage_start_time < p.price_end_time OR p.price_end_time IS NULL)
WHERE u.custom_tags['project'] = 'niryatpath'
GROUP BY u.usage_date
"""

# COMMAND ----------

# SOLUTION 2
strange_days = """
SELECT d.job, d.usage_date, d.usage_quantity
FROM usage AS d
INNER JOIN usage AS other ON d.job = other.job AND d.usage_date <> other.usage_date
GROUP BY d.job, d.usage_date, d.usage_quantity
HAVING d.usage_quantity > 3 * MEDIAN(other.usage_quantity)
"""
