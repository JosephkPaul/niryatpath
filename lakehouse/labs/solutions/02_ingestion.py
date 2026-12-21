# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 2. Try first, then compare.

# COMMAND ----------


# SOLUTION 1
def load_typed() -> None:
    stream = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "json")
        .option("rescuedDataColumn", "_rescued_data")
        .schema("id STRING, value DOUBLE")
        .load(f"{FOLDER}/landing")
    )
    query = (
        stream.writeStream.option("checkpointLocation", f"{FOLDER}/state_typed")
        .trigger(availableNow=True)
        .toTable("typed")
    )
    query.awaitTermination()


# COMMAND ----------


# SOLUTION 2
def tool_for(source: str, files_per_day: int = 0) -> str:
    if source == "files":
        return "Auto Loader" if files_per_day > 1000 else "COPY INTO"
    if source in {"kafka", "kinesis", "pubsub"}:
        return "Structured Streaming"
    if "look something up" in source:
        return "Lakehouse Federation"
    return "Lakeflow Connect"
