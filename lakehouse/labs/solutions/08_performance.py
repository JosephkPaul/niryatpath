# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 8. Try first, then compare.

# COMMAND ----------


# SOLUTION 1
def fast_report() -> DataFrame:
    value = F.col("value_eur")
    size = (
        F.when(value.isNull(), "unknown")
        .when(value >= 1e8, "large")
        .when(value >= 1e6, "medium")
        .otherwise("small")
    )
    india = spark.table("imports").where("year = 2025 AND partner = 'IN'").select("hs6", size.alias("size"))
    chapters = spark.table("opportunity").select("hs6", "chapter")
    return india.join(F.broadcast(chapters), "hs6").groupBy("chapter", "size").count()


# COMMAND ----------

# SOLUTION 2
spark.sql("DROP TABLE IF EXISTS for_suppliers")
rows.repartitionByRange(16, "partner", "year").write.format("delta").saveAsTable("for_suppliers")
# On Databricks: CREATE TABLE for_suppliers CLUSTER BY (partner, year) AS SELECT ...

# COMMAND ----------


# SOLUTION 3
def salted(rows: DataFrame) -> DataFrame:
    return rows.withColumn("salt", (F.rand(seed=1) * 32).cast("int"))


def count_per_key(rows: DataFrame) -> DataFrame:
    first = salted(rows).groupBy("key", "salt").agg(F.sum("n").alias("part"))
    return first.groupBy("key").agg(F.sum("part").alias("total"))
