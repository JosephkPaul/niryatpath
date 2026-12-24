# Databricks notebook source
# MAGIC %md
# MAGIC # 10. Jobs and deployment: from a notebook to production
# MAGIC
# MAGIC **You learn:** jobs as code, conditions and loops, repair runs, environments, CI/CD without passwords, and debugging.
# MAGIC **Exam topics:** Debugging and deploying, Monitoring and alerting.
# MAGIC **Time:** about 90 minutes, half of it in a terminal.
# MAGIC
# MAGIC Nobody should click in production. Everything this project needs on Databricks is in `databricks.yml` and `resources/`. That is a **Declarative Automation Bundle** (the old name is
# MAGIC Databricks Asset Bundle). A deployment compares these files with the workspace and changes only the differences.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

import yaml
from niryat_lakehouse.labs import practice

practice(spark, "jobs")

# COMMAND ----------

# MAGIC %md
# MAGIC ## In the terminal
# MAGIC
# MAGIC ```
# MAGIC cd lakehouse
# MAGIC databricks auth login --host https://<your workspace>   # signs in with the browser, no password in a file
# MAGIC databricks bundle validate
# MAGIC databricks bundle plan                                  # what would change?
# MAGIC databricks bundle deploy                                # target dev: names start with [dev your_name]
# MAGIC databricks bundle run refresh
# MAGIC databricks bundle destroy                               # removes everything of the target again
# MAGIC ```
# MAGIC
# MAGIC | Target | Who deploys | Names | Triggers |
# MAGIC |---|---|---|---|
# MAGIC | `dev` | you | `[dev you] …`, own schemas | paused |
# MAGIC | `staging` | the release workflow | `[staging] …` | paused, runs once per release |
# MAGIC | `prod` | the release workflow, after a person approved it | plain | active |

# COMMAND ----------

# MAGIC %md
# MAGIC ## Read our job
# MAGIC
# MAGIC Open `resources/jobs.yml` and find these six ideas in the job `refresh`:
# MAGIC
# MAGIC 1. **File arrival trigger:** the job waits for files, not for a clock.
# MAGIC 2. **Task values:** `{{tasks.quality.output.first_row.broken_percent}}` is a result of an SQL file.
# MAGIC 3. **Condition:** `good_enough` decides which branch runs.
# MAGIC 4. **Loop:** `for_each_task` runs the same task for three tables, at the same time.
# MAGIC 5. **Retries** only where a second try makes sense: the export, not the quality check.
# MAGIC 6. **A clear end:** `too_many_broken_rows` fails with a sentence that a person understands.

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Management wants a weekly report. Write the YAML of a **list with two tasks**:
# MAGIC
# MAGIC * `make_report` is a Python file (`../jobs/report.py`) in the environment `python`, with two retries and a timeout of 20 minutes.
# MAGIC * `tell_someone` is another Python file (`../jobs/tell.py`), and runs **only if at least one** earlier task failed.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC The field is called <code>run_if</code>. Its default is <code>ALL_SUCCESS</code>.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 1
tasks_yaml = """
- task_key: make_report
"""

# COMMAND ----------

# CHECK 1
report, tell = yaml.safe_load(tasks_yaml)
assert report["task_key"] == "make_report" and tell["task_key"] == "tell_someone"
assert report["spark_python_task"]["python_file"] == "../jobs/report.py"
assert (report["max_retries"], report["timeout_seconds"], report["environment_key"]) == (2, 1200, "python")
assert tell["depends_on"] == [{"task_key": "make_report"}] and tell["run_if"] == "AT_LEAST_ONE_FAILED"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## When a run fails
# MAGIC
# MAGIC 1. Read the **first** error, not the last one. Later tasks often fail only because the first one did.
# MAGIC 2. **Repair run** starts only the failed tasks and those after them. The good ones stay.
# MAGIC 3. That only works if every task can run twice. Look at `jobs/export_table.py`: it writes the whole file again, so a second run does no harm.
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC This task fails on its second run, and even worse: if it stops in the middle, the numbers are wrong for ever. Repair the function: it must be safe to repeat, for the same day and for
# MAGIC several days.

# COMMAND ----------

spark.sql("CREATE TABLE daily_answers (event_date DATE, outcome STRING, answers BIGINT) USING delta")
days = [row[0] for row in spark.sql("SELECT DISTINCT event_date FROM answers ORDER BY 1 LIMIT 2").collect()]

# COMMAND ----------


# YOUR TURN 2
def load_day(day) -> None:
    rows = spark.table("answers").where(f"event_date = DATE'{day}'").groupBy("event_date", "outcome").count()
    rows.withColumnRenamed("count", "answers").write.mode("append").saveAsTable("daily_answers")


# COMMAND ----------

# CHECK 2
spark.sql("DELETE FROM daily_answers")
for day in (days[0], days[1], days[0], days[0]):
    load_day(day)
right = {str(day): spark.table("answers").where(f"event_date = DATE'{day}'").count() for day in days}
found = {
    str(row[0]): row[1]
    for row in spark.sql("SELECT event_date, SUM(answers) FROM daily_answers GROUP BY 1").collect()
}
assert found == right, (found, right)
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## CI/CD without passwords
# MAGIC
# MAGIC `.github/workflows/lakehouse-release.yml` deploys. GitHub proves its identity to Databricks with a short token (OpenID Connect), and Databricks lets a **service principal** in, but only for this repository
# MAGIC and this environment. There is no secret that somebody could copy.
# MAGIC
# MAGIC 1. Every pull request: tests on open-source Spark, and `bundle validate` and `plan` against a pretend workspace (`tests/fake_workspace.py`).
# MAGIC 2. A person starts the release: deploy to `staging` and run the whole job once.
# MAGIC 3. A person approves the environment `production`: deploy to `prod`.
# MAGIC
# MAGIC To go back, deploy the older commit. Tables are different: code goes back with git, and data goes back with `RESTORE` (lab 1).
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. Which settings does `mode: development` change, and which mistake does each of them prevent?
# MAGIC 2. A job needs 50 tasks that differ only in a name. How do you write that?
# MAGIC 3. Somebody changed the job in the browser. What does the next deployment do?
