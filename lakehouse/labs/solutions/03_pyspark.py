# Databricks notebook source
# MAGIC %md
# MAGIC Solutions for lab 3. Try first, then compare.

# COMMAND ----------


# SOLUTION 1
def with_top_rival(imports: DataFrame) -> DataFrame:
    latest = imports.agg(F.max("year").alias("year"))
    value, partner = F.col("value_eur"), F.col("partner")
    rival = partner.isin("BD", "CN", "PK", "TR", "VN") & (value > 0)
    return (
        imports.join(F.broadcast(latest), "year")
        .groupBy("hs6")
        .agg(
            F.sum(F.when(partner == "IN", value).otherwise(0.0)).alias("india_eur"),
            F.max_by("partner", F.when(rival, value)).alias("top_rival"),
        )
    )


# COMMAND ----------


# SOLUTION 2
def with_sessions(events: DataFrame) -> DataFrame:
    person = Window.partitionBy("user_ref").orderBy("event_time")
    pause = F.unix_timestamp("event_time") - F.unix_timestamp(F.lag("event_time").over(person))
    starts = F.when(pause.isNull() | (pause > 30 * 60), 1).otherwise(0)
    until_here = person.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    return (
        events.withColumn("_starts", starts)
        .withColumn("session", F.sum("_starts").over(until_here).cast("int"))
        .drop("_starts")
    )


# COMMAND ----------


# SOLUTION 3
def fast_trend(rows: DataFrame) -> DataFrame:
    slope = F.regr_slope("value_eur", "year")
    return rows.groupBy("hs6").agg(F.coalesce(slope, F.lit(0.0)).alias("euro_per_year"))
