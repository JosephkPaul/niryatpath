# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 9. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
mask_email = """
CREATE OR REPLACE FUNCTION mask_email(email STRING) RETURNS STRING
RETURN CASE
  WHEN email IS NULL THEN NULL
  WHEN email LIKE '%_@_%' THEN CONCAT(LEFT(email, 1), '***@', SUBSTRING_INDEX(email, '@', -1))
  ELSE '***'
END
"""

# COMMAND ----------

# SOLUTION 2
# First the sources, so that nothing brings the row back. Then the table, then its hidden rows, then the old files.
order = ["D", "B", "C", "A"]
