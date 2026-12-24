# Databricks notebook source
# MAGIC %md
# MAGIC # 3. PySpark: small functions, big tables
# MAGIC
# MAGIC **You learn:** testable transformations, joins, window functions, nested data, and Python on the workers.
# MAGIC **Exam topics:** Developing code for data processing, Data transformation, Debugging (unit tests).
# MAGIC **Time:** about 75 minutes.
# MAGIC
# MAGIC Two ideas carry this lab:
# MAGIC
# MAGIC 1. A DataFrame is a **plan**, not data. Nothing runs until you ask for a result.
# MAGIC 2. A transformation is a **function from DataFrame to DataFrame**. Then you can test it with four invented rows.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F
from pyspark.testing import assertDataFrameEqual

practice(spark, "pyspark")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Columns are expressions
# MAGIC
# MAGIC `F.col("a") + 1` calculates nothing. It describes a calculation. `withColumns` adds several columns in one step, which keeps
# MAGIC the plan small. A loop with hundreds of `withColumn` calls makes the optimizer slow.

# COMMAND ----------


def with_unit_price(rows: DataFrame) -> DataFrame:
    """Euro per kilogram. try_divide gives NULL instead of an error when the quantity is 0."""
    return rows.withColumns(
        {
            "kilograms": F.col("quantity_100kg") * 100,
            "eur_per_kg": F.round(F.try_divide("value_eur", F.col("quantity_100kg") * 100), 2),
        }
    )


display(spark.table("imports").where("hs6 = '610910' AND year = 2025").transform(with_unit_price))

# COMMAND ----------

# MAGIC %md
# MAGIC ## A test needs four rows, not four million

# COMMAND ----------

example = spark.createDataFrame(
    [("a", 500.0, 1.0), ("b", 10.0, 0.0)], "hs6 STRING, value_eur DOUBLE, quantity_100kg DOUBLE"
)
expected = spark.createDataFrame(
    [("a", 500.0, 1.0, 100.0, 5.0), ("b", 10.0, 0.0, 0.0, None)],
    "hs6 STRING, value_eur DOUBLE, quantity_100kg DOUBLE, kilograms DOUBLE, eur_per_kg DOUBLE",
)
assertDataFrameEqual(with_unit_price(example), expected)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Windows: look at the neighbours of a row
# MAGIC
# MAGIC A window function keeps every row and adds a value from a group around it: a share, a rank, or last year's number.

# COMMAND ----------

product = Window.partitionBy("hs6", "year")
timeline = Window.partitionBy("hs6", "partner").orderBy("year")
position = spark.table("imports").withColumns(
    {
        "share": F.col("value_eur") / F.sum("value_eur").over(product),
        "rank": F.rank().over(product.orderBy(F.desc("value_eur"))),
        "growth": F.try_divide(F.col("value_eur"), F.lag("value_eur").over(timeline)) - 1,
    }
)
display(position.where("hs6 = '610910' AND partner = 'IN'").orderBy("year"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Who is India's strongest rival for each product? Write a function that takes rows like `imports` and returns one row per
# MAGIC product with the columns `hs6`, `india_eur` and `top_rival`:
# MAGIC
# MAGIC * only the latest year in the data,
# MAGIC * rivals are Bangladesh, China, Pakistan, Türkiye and Viet Nam (`BD CN PK TR VN`),
# MAGIC * `india_eur` is 0 if India sells nothing, and `top_rival` is NULL if no rival sells anything.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC One <code>groupBy</code> is enough. <code>F.max_by("partner", "value_eur")</code> gives the partner with the largest value, and
# MAGIC <code>F.when</code> without <code>otherwise</code> gives NULL, which <code>max_by</code> ignores.
# MAGIC </details>

# COMMAND ----------


# YOUR TURN 1
def with_top_rival(imports: DataFrame) -> DataFrame:
    return imports.select("hs6").distinct().withColumns({"india_eur": F.lit(0.0), "top_rival": F.lit("?")})


# COMMAND ----------

# CHECK 1
small = spark.createDataFrame(
    [
        ("a", "IN", 2025, 5.0),
        ("a", "CN", 2025, 9.0),
        ("a", "US", 2025, 99.0),
        ("a", "BD", 2024, 50.0),
        ("b", "US", 2025, 1.0),
        ("c", "VN", 2025, 3.0),
        ("c", "TR", 2025, 2.0),
    ],
    "hs6 STRING, partner STRING, year INT, value_eur DOUBLE",
)
wanted = [("a", 5.0, "CN"), ("b", 0.0, None), ("c", 0.0, "VN")]
assertDataFrameEqual(
    with_top_rival(small).select("hs6", "india_eur", "top_rival"),
    spark.createDataFrame(wanted, "hs6 STRING, india_eur DOUBLE, top_rival STRING"),
)
# The gold table answers the same question with SQL, so both must agree on the real data.
gold = spark.table("opportunity").select("hs6", F.col("top_rival").alias("in_gold"))
different = with_top_rival(spark.table("imports")).join(gold, "hs6").where("NOT (top_rival <=> in_gold)")
assert different.count() == 0
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Joins
# MAGIC
# MAGIC | Join | Use it for |
# MAGIC |---|---|
# MAGIC | `inner`, `left` | adding columns |
# MAGIC | `left_semi` | "rows that have a partner over there", never makes duplicates |
# MAGIC | `left_anti` | "rows without a partner over there", for example missing data |
# MAGIC | `broadcast(small)` | sends a small table to every worker, so the big one does not move |
# MAGIC
# MAGIC A join on a column with NULLs loses those rows. `<=>` (`eqNullSafe`) treats two NULLs as equal.

# COMMAND ----------

without_name = spark.table("opportunity").join(spark.table("names"), "hs6", "left_anti")
print(without_name.count(), "products have no everyday name yet")
with_sector = spark.table("opportunity").join(
    F.broadcast(spark.table("chapters").select("chapter", "sector")), "chapter"
)
display(
    with_sector.groupBy("sector").agg(F.sum("yearly_saving_eur").alias("saving")).orderBy(F.desc("saving"))
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Nested data
# MAGIC
# MAGIC `topics` is an array. `explode` makes one row per element. Functions such as `transform`, `filter` and `aggregate` work inside
# MAGIC the array, without a shuffle.

# COMMAND ----------

answers = spark.table("answers")
display(answers.select(F.explode("topics").alias("topic")).groupBy("topic").count())
display(answers.select("topics", F.transform("topics", lambda topic: F.upper(topic)).alias("loud")).limit(3))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC A **session** is a row of questions from one person with breaks of at most 30 minutes. Add a column `session` to the
# MAGIC answers: 1 for the first session of a person, 2 for the second, and so on.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC First mark every answer that starts a new session (<code>lag</code> and a comparison), then add up the marks from the first row
# MAGIC to the current one. This pattern has a name: "gaps and islands".
# MAGIC </details>

# COMMAND ----------


# YOUR TURN 2
def with_sessions(events: DataFrame) -> DataFrame:
    return events.withColumn("session", F.lit(1))


# COMMAND ----------

# CHECK 2
clicks = spark.sql("""
    SELECT user_ref, TIMESTAMP(moment) AS event_time FROM VALUES
      ('x', '2026-12-01 10:00:00'), ('x', '2026-12-01 10:30:00'), ('x', '2026-12-01 11:01:00'),
      ('x', '2026-12-02 11:01:00'), ('y', '2026-12-01 10:10:00') AS v(user_ref, moment)
""")
rows = with_sessions(clicks).orderBy("user_ref", "event_time").collect()
assert [row["session"] for row in rows] == [1, 1, 2, 3, 1]
assert with_sessions(answers).count() == answers.count()
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Python on the workers
# MAGIC
# MAGIC Built-in functions run inside the engine and are almost always faster. Python is right when the logic already exists in
# MAGIC Python. Our treaty logic does: `transforms.staging_curve` sends batches of rows to it with `mapInPandas`.
# MAGIC
# MAGIC | Tool | One call gets | Use it for |
# MAGIC |---|---|---|
# MAGIC | `udf` | one row | last resort |
# MAGIC | `pandas_udf` | a column as a pandas Series | a formula |
# MAGIC | `mapInPandas` | a batch of rows | any number of rows out |
# MAGIC | `applyInPandas` | a whole group | one model or fit per group |

# COMMAND ----------

import numpy as np
import pandas as pd


def trend(group: pd.DataFrame) -> pd.DataFrame:
    """A straight line through the years: how many euro more per year?"""
    slope = np.polyfit(group["year"], group["value_eur"], 1)[0] if len(group) > 1 else 0.0
    return pd.DataFrame({"hs6": [group["hs6"].iloc[0]], "euro_per_year": [float(slope)]})


textiles = spark.table("imports").where("partner = 'IN' AND hs6 LIKE '61%'")
display(
    textiles.groupBy("hs6")
    .applyInPandas(trend, "hs6 STRING, euro_per_year DOUBLE")
    .orderBy(F.desc("euro_per_year"))
)

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 3
# MAGIC
# MAGIC The same result without Python on the workers. The engine has an aggregate function for it. Then compare the plans with
# MAGIC `explain()`: which one has a Python step?

# COMMAND ----------


# YOUR TURN 3
def fast_trend(rows: DataFrame) -> DataFrame:
    return rows.groupBy("hs6").agg(F.lit(0.0).alias("euro_per_year"))


# COMMAND ----------

# CHECK 3
slow = textiles.groupBy("hs6").applyInPandas(trend, "hs6 STRING, euro_per_year DOUBLE")
both = slow.join(fast_trend(textiles).withColumnRenamed("euro_per_year", "fast"), "hs6")
assert both.count() == textiles.select("hs6").distinct().count()
assert both.where("ABS(euro_per_year - fast) > 1e-3 * (1 + ABS(euro_per_year))").count() == 0
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. Which of these start a job: `select`, `count`, `groupBy`, `write`, `limit`, `collect`?
# MAGIC 2. Why is `collect()` on a big table dangerous, and what do you do instead?
# MAGIC 3. On serverless compute your notebook talks to Spark through **Spark Connect**. What does not work there? (Think of RDDs.)
