# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 12. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
fusion = """
SELECT question, id, SUM(1 / (60 + rank)) AS points
FROM found
GROUP BY question, id
QUALIFY ROW_NUMBER() OVER (PARTITION BY question ORDER BY points DESC, id) <= 2
"""

# COMMAND ----------

# SOLUTION 2
search_quality = """
WITH first_hits AS (
  SELECT a.question, MIN(r.position) AS position
  FROM right_answers AS a
  LEFT JOIN results AS r ON a.question = r.question AND a.id = r.id
  GROUP BY a.question
)
SELECT
  AVG(CASE WHEN position <= 3 THEN 1.0 ELSE 0.0 END) AS hit_at_3,
  AVG(COALESCE(1 / position, 0)) AS mrr
FROM first_hits
"""
