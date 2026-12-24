# Databricks notebook source
# MAGIC %md
# MAGIC # 2. Getting files in: Auto Loader and COPY INTO
# MAGIC
# MAGIC **You learn:** incremental file loading, checkpoints, new columns, rescued data, and how to choose a tool.
# MAGIC **Exam topics:** Data ingestion and acquisition.
# MAGIC **Time:** about 45 minutes. Auto Loader exists only on Databricks, and the Free Edition is enough.
# MAGIC
# MAGIC The problem sounds easy: "load the new files". It is not. Which files are new? What if the job stops in the middle? What if a
# MAGIC file arrives twice, or has one more column? Auto Loader (`cloudFiles`) answers all of that with a checkpoint.
# MAGIC Our pipeline uses it in `pipelines/bronze.py`, and `src/niryat_lakehouse/open_source.py` shows how much code you
# MAGIC need without it.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

# ONLY ON DATABRICKS
from niryat_lakehouse.labs import practice

mine = practice(spark, "ingestion")
spark.sql("CREATE VOLUME IF NOT EXISTS files")
catalog = spark.sql("SELECT current_catalog()").first()[0]
FOLDER = f"/Volumes/{catalog}/{mine}/files"


def arrive(name: str, *lines: str) -> None:
    """A new file arrives in the volume."""
    dbutils.fs.put(f"{FOLDER}/landing/{name}", "\n".join(lines), True)


arrive("monday.json", '{"id": "1", "value": "10"}', '{"id": "2", "value": "20"}')

# COMMAND ----------

# MAGIC %md
# MAGIC ## The first load
# MAGIC
# MAGIC Three options matter:
# MAGIC
# MAGIC * `cloudFiles.schemaLocation` keeps the columns that Auto Loader found.
# MAGIC * `checkpointLocation` keeps the list of files that are done, together with the result, in one transaction. That gives
# MAGIC   "exactly once".
# MAGIC * `trigger(availableNow=True)` loads everything that is there and then stops. You pay for minutes instead of a whole day.

# COMMAND ----------

# ONLY ON DATABRICKS


def load(**options: str) -> int:
    """Loads new files into the table ``raw`` and returns the number of rows that were added."""
    before = spark.table("raw").count() if spark.catalog.tableExists("raw") else 0
    stream = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("cloudFiles.schemaLocation", f"{FOLDER}/state")
        .options(**options)
        .load(f"{FOLDER}/landing")
        .selectExpr("*", "_metadata.file_name AS source_file")
    )
    query = (
        stream.writeStream.option("checkpointLocation", f"{FOLDER}/state")
        .option("mergeSchema", "true")
        .trigger(availableNow=True)
        .toTable("raw")
    )
    query.awaitTermination()
    return spark.table("raw").count() - before


print(load(), "rows, then", load(), "rows: the second run finds nothing new")
display(spark.table("raw"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## A new column appears
# MAGIC
# MAGIC With the default mode (`addNewColumns`) the stream **stops once** with `UnknownFieldException`, after it has saved the new
# MAGIC schema. The next start continues with the new column. That is why jobs with Auto Loader need a retry.

# COMMAND ----------

# ONLY ON DATABRICKS
arrive("tuesday.json", '{"id": "3", "value": "30", "channel": "web"}')
try:
    load()
except Exception as error:
    print("Stopped:", type(error).__name__)
print(load(), "row after the restart")
display(spark.table("raw"))

# COMMAND ----------

# MAGIC %md
# MAGIC | `schemaEvolutionMode` | What happens with a new column |
# MAGIC |---|---|
# MAGIC | `addNewColumns` | stops once, then goes on with the column |
# MAGIC | `rescue` | never stops, the new field goes to `_rescued_data` |
# MAGIC | `failOnNewColumns` | stops until a person changes the schema |
# MAGIC | `none` | ignores the field |
# MAGIC
# MAGIC Our own application may add fields, so its feeds use `addNewColumns`. Official files should not change without anybody
# MAGIC noticing, so those feeds have a fixed schema and collect surprises in `_rescued_data`.

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Wednesday's file has a value that is not a number. Load it into a new table `typed` in which `value` is a `DOUBLE`, **without
# MAGIC losing the bad value**. The stream must not stop.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC Give the reader a schema with <code>.schema("id STRING, value DOUBLE")</code> and the option
# MAGIC <code>rescuedDataColumn</code>. Take a new checkpoint folder, because this is another stream.
# MAGIC </details>

# COMMAND ----------

# ONLY ON DATABRICKS
arrive("wednesday.json", '{"id": "4", "value": "a lot"}')

# COMMAND ----------


# YOUR TURN 1
def load_typed() -> None: ...


# COMMAND ----------

# ONLY ON DATABRICKS
# CHECK 1
load_typed()
typed = spark.table("typed")
assert dict(typed.dtypes)["value"] == "double"
assert typed.count() == 4, "all files, all rows"
bad = typed.where("id = '4'").first()
assert bad["value"] is None and "a lot" in bad["_rescued_data"], "the bad value is kept"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## COPY INTO: the small sister
# MAGIC
# MAGIC `COPY INTO` is one SQL statement that also remembers its files. It is fine for thousands of files. Auto Loader is better for
# MAGIC millions of files, for changing schemas, and as the start of a stream.

# COMMAND ----------

# ONLY ON DATABRICKS
spark.sql("CREATE TABLE copied (id STRING, value STRING)")
copy = f"""
COPY INTO copied FROM (SELECT id, value FROM '{FOLDER}/landing')
FILEFORMAT = JSON
"""
display(spark.sql(copy))
display(spark.sql(copy))  # 0 rows: the files are known

# COMMAND ----------

# MAGIC %md
# MAGIC ## Which tool for which source?
# MAGIC
# MAGIC | Source | Tool |
# MAGIC |---|---|
# MAGIC | Files that keep arriving | Auto Loader |
# MAGIC | A few files, once a day, SQL only | `COPY INTO` or `read_files()` in a streaming table |
# MAGIC | Salesforce, SAP, SQL Server and others | Lakeflow Connect |
# MAGIC | Kafka, Kinesis, Pub/Sub | Structured Streaming with that source |
# MAGIC | Another database that you only want to query | Lakehouse Federation (lab 9) |
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC Write a function that decides like this table. It gets the kind of source and the number of files per day.

# COMMAND ----------


# YOUR TURN 2
def tool_for(source: str, files_per_day: int = 0) -> str:
    """Returns "Auto Loader", "COPY INTO", "Lakeflow Connect", "Structured Streaming" or "Lakehouse Federation"."""
    return "?"


# COMMAND ----------

# CHECK 2
assert tool_for("files", 5) == "COPY INTO"
assert tool_for("files", 50_000) == "Auto Loader"
assert tool_for("salesforce") == "Lakeflow Connect"
assert tool_for("kafka") == "Structured Streaming"
assert tool_for("postgres, only to look something up") == "Lakehouse Federation"
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. What happens if you delete the checkpoint folder and start the stream again?
# MAGIC 2. How does Auto Loader find new files? Compare "directory listing" with "file events".
# MAGIC 3. Why does the bronze table keep everything as text?
