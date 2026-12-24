# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 10. Try first, then compare.

# COMMAND ----------

# SOLUTION 1
tasks_yaml = """
- task_key: make_report
  environment_key: python
  max_retries: 2
  timeout_seconds: 1200
  spark_python_task:
    python_file: ../jobs/report.py
- task_key: tell_someone
  depends_on:
    - task_key: make_report
  run_if: AT_LEAST_ONE_FAILED
  environment_key: python
  spark_python_task:
    python_file: ../jobs/tell.py
"""

# COMMAND ----------


# SOLUTION 2
def load_day(day) -> None:
    # One transaction that replaces exactly this day. A MERGE would leave rows of outcomes that no longer exist.
    spark.sql(f"""
        INSERT INTO daily_answers REPLACE WHERE event_date = DATE'{day}'
        SELECT event_date, outcome, COUNT(*) FROM answers WHERE event_date = DATE'{day}' GROUP BY event_date, outcome
    """)
