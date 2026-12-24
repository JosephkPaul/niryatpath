# Databricks notebook source
# MAGIC %md
# MAGIC # 1. Delta Lake: tables that remember
# MAGIC
# MAGIC **You learn:** MERGE, the change feed, time travel, constraints, clustering, deletion vectors.
# MAGIC **Exam topics:** Developing code, Data transformation, Cost and performance.
# MAGIC **Time:** about 60 minutes.
# MAGIC
# MAGIC A Delta table is a folder of Parquet files and a log. Every change adds one file to the log, for example
# MAGIC `_delta_log/00000000000000000003.json`. It says which Parquet files were added and which no longer count.
# MAGIC Everything in this lab follows from that: transactions, time travel, and a feed of changes.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

practice(spark, "delta")

# COMMAND ----------

# MAGIC %md
# MAGIC ## A table with a change feed
# MAGIC
# MAGIC `CLUSTER BY` asks Delta to keep rows with a similar code in the same files (liquid clustering). It replaces both
# MAGIC partitions and `ZORDER` for new tables, and you can change the columns later without writing the table again.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE TABLE trade
# MAGIC CLUSTER BY (hs6)
# MAGIC TBLPROPERTIES (delta.enableChangeDataFeed = true)
# MAGIC COMMENT 'EU imports of 2025 from three suppliers'
# MAGIC AS SELECT hs6, partner, value_eur FROM imports WHERE year = 2025 AND partner IN ('IN', 'BD', 'VN');

# COMMAND ----------

# MAGIC %md
# MAGIC ## MERGE: insert, update and delete in one transaction
# MAGIC
# MAGIC Eurostat corrects its numbers. A correction can change a value, bring a new row, or take one back.
# MAGIC Readers see either the old table or the new one, never something in between.

# COMMAND ----------

corrections = spark.createDataFrame(
    [
        ("610910", "IN", 900.0, "change", 1),
        ("610910", "IN", 950.0, "change", 2),  # the same row was corrected twice, and number 2 is newer
        ("999999", "IN", 10.0, "change", 1),  # a new product
        ("610910", "VN", None, "delete", 1),
    ],
    "hs6 STRING, partner STRING, value_eur DOUBLE, action STRING, number INT",
)
corrections.createOrReplaceTempView("corrections")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Write the MERGE. Three rules make it safe for real life:
# MAGIC
# MAGIC 1. MERGE fails if two source rows match the same target row. So only the newest correction of each key may go in.
# MAGIC 2. Rows with the action `delete` must disappear.
# MAGIC 3. The second run must change nothing. Jobs get repeated.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC The source can be a query: <code>USING (SELECT … QUALIFY ROW_NUMBER() OVER (PARTITION BY … ORDER BY …) = 1) AS s</code>.
# MAGIC There can be several <code>WHEN MATCHED AND … THEN</code> branches, and the first one that fits wins.
# MAGIC A row that does not exist must not be inserted by a <code>delete</code>.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 1
merge = """
SELECT 'write MERGE INTO trade AS t USING ... here'
"""

# COMMAND ----------

# CHECK 1
before = spark.sql("SELECT COUNT(*) AS n FROM trade VERSION AS OF 0").first()["n"]
for _ in range(2):
    spark.sql(merge).collect()
    now = {
        (row["hs6"], row["partner"]): row["value_eur"]
        for row in spark.table("trade").where("hs6 IN ('610910', '999999')").collect()
    }
    assert now[("610910", "IN")] == 950.0, "the newest correction wins"
    assert now[("999999", "IN")] == 10.0, "a new product is inserted"
    assert ("610910", "VN") not in now, "a deleted row is gone"
    assert ("610910", "BD") in now, "other rows stay"
    assert spark.table("trade").count() == before, "one row more, one row less"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Time travel and the history
# MAGIC
# MAGIC Every version stays readable until `VACUUM` removes files that no current version needs. The default is 7 days.

# COMMAND ----------

# MAGIC %sql
# MAGIC DESCRIBE HISTORY trade;
# MAGIC SELECT * FROM trade VERSION AS OF 0 WHERE hs6 = '610910';
# MAGIC SELECT * FROM trade WHERE hs6 = '610910';

# COMMAND ----------

# MAGIC %md
# MAGIC ## The change feed
# MAGIC
# MAGIC `table_changes` returns the rows that changed, and how: `insert`, `delete`, `update_preimage` (the old row) and
# MAGIC `update_postimage` (the new row). The next table can then process a few changed rows instead of everything. Our search
# MAGIC index does that: it embeds only notes that changed.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT _change_type, _commit_version, hs6, partner, value_eur FROM table_changes('trade', 1) ORDER BY hs6, partner;

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC From the change feed alone, calculate by how much the total of each supplier changed: columns `partner` and
# MAGIC `difference`, only for changes since version 1.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC New rows count with plus, old rows with minus. Which two change types are "old"?
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 2
difference_per_partner = """
SELECT 'IN' AS partner, 0.0 AS difference
"""

# COMMAND ----------

# CHECK 2
found = {row["partner"]: row["difference"] for row in spark.sql(difference_per_partner).collect()}
totals = "SELECT partner, SUM(value_eur) AS total FROM trade {} GROUP BY partner"
old = {row["partner"]: row["total"] for row in spark.sql(totals.format("VERSION AS OF 0")).collect()}
new = {row["partner"]: row["total"] for row in spark.sql(totals.format("")).collect()}
assert set(found) == {"IN", "VN"}, "only suppliers with a change"
for partner, value in found.items():
    assert abs(value - (new[partner] - old[partner])) < 0.01, partner
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Constraints: the table defends itself
# MAGIC
# MAGIC `NOT NULL` and `CHECK` are enforced. A transaction that breaks one fails as a whole. `PRIMARY KEY` and `FOREIGN KEY` in
# MAGIC Unity Catalog are only information: they help the optimizer and tools, but nobody checks them.

# COMMAND ----------

spark.sql("ALTER TABLE trade ADD CONSTRAINT value_is_not_negative CHECK (value_eur >= 0)")
try:
    spark.sql("INSERT INTO trade VALUES ('610910', 'PK', -5)")
except Exception as error:
    print("Refused:", str(error).splitlines()[0][:120])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Files: what a small change costs
# MAGIC
# MAGIC Parquet files cannot be changed. Without **deletion vectors**, deleting one row means to write its whole file again. With them,
# MAGIC Delta writes a small list of deleted positions, and readers skip those rows. `OPTIMIZE` cleans up later.

# COMMAND ----------

# MAGIC %sql
# MAGIC ALTER TABLE trade SET TBLPROPERTIES (delta.enableDeletionVectors = true);
# MAGIC DELETE FROM trade WHERE hs6 = '999999';

# COMMAND ----------

last = spark.sql("DESCRIBE HISTORY trade LIMIT 1").first()["operationMetrics"]
print({name: last.get(name) for name in ("numDeletedRows", "numRemovedFiles", "numDeletionVectorsAdded")})

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 3
# MAGIC
# MAGIC Someone ran `DELETE FROM trade WHERE partner = 'BD'` by mistake. Undo it with one statement, and keep the history honest:
# MAGIC both the mistake and the repair stay visible in `DESCRIBE HISTORY`.

# COMMAND ----------

good_version = spark.sql("DESCRIBE HISTORY trade LIMIT 1").first()["version"]
spark.sql("DELETE FROM trade WHERE partner = 'BD'")

# COMMAND ----------

# YOUR TURN 3
repair = "SELECT 'one statement, and you may use good_version'"

# COMMAND ----------

# CHECK 3
spark.sql(repair).collect()
history = [row["operation"] for row in spark.sql("DESCRIBE HISTORY trade LIMIT 2").collect()]
assert spark.table("trade").where("partner = 'BD'").count() > 0, "the rows of Bangladesh are back"
assert history == ["RESTORE", "DELETE"], "both steps stay visible"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Only on Databricks
# MAGIC
# MAGIC * **Predictive optimization** runs `OPTIMIZE`, `VACUUM` and `ANALYZE` for managed tables by itself. `CLUSTER BY AUTO` even picks
# MAGIC   the columns from the queries that people run. Our gold tables use it (`pipelines/gold.py`).
# MAGIC * **UniForm** lets Iceberg readers read the same files.
# MAGIC * Managed or external? Take managed tables, unless another system must write to the same folder.
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. Two jobs write to the same table at the same moment. What does Delta do, and when does one of them fail?
# MAGIC 2. Why can `VACUUM` with a short retention break a streaming reader?
# MAGIC 3. When is a full overwrite better than a MERGE?
