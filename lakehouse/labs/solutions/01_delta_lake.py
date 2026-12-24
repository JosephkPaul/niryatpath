# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 1. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
merge = """
MERGE INTO trade AS t
USING (
  SELECT * FROM corrections
  QUALIFY ROW_NUMBER() OVER (PARTITION BY hs6, partner ORDER BY number DESC) = 1
) AS s
ON t.hs6 = s.hs6 AND t.partner = s.partner
WHEN MATCHED AND s.action = 'delete' THEN DELETE
WHEN MATCHED AND t.value_eur IS DISTINCT FROM s.value_eur THEN UPDATE SET value_eur = s.value_eur
WHEN NOT MATCHED AND s.action <> 'delete' THEN INSERT (hs6, partner, value_eur) VALUES (s.hs6, s.partner, s.value_eur)
"""

# COMMAND ----------

# SOLUTION 2
difference_per_partner = """
SELECT
  partner,
  SUM(CASE WHEN _change_type IN ('insert', 'update_postimage') THEN value_eur ELSE -value_eur END) AS difference
FROM table_changes('trade', 1)
GROUP BY partner
"""

# COMMAND ----------

# SOLUTION 3
repair = f"RESTORE TABLE trade TO VERSION AS OF {good_version}"
