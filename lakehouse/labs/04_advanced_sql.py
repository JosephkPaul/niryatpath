# Databricks notebook source
# MAGIC %md
# MAGIC # 4. Advanced SQL: one question, one query
# MAGIC
# MAGIC **You learn:** window frames, QUALIFY, ROLLUP, PIVOT, recursion, arrays, pipe syntax and SQL scripts.
# MAGIC **Exam topics:** Developing code for data processing, Data transformation.
# MAGIC **Time:** about 90 minutes.
# MAGIC
# MAGIC Real queries of this project use all of this: `data/sql/04_trade_position.sql` for shares and growth, and
# MAGIC `services/console/src/niryat_console/sql/products.sql` for a running share. Read them after this lab.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

practice(spark, "sql")

# COMMAND ----------

# MAGIC %md
# MAGIC ## The order in which SQL works
# MAGIC
# MAGIC You write `SELECT` first, but it runs late: `FROM` → `WHERE` → `GROUP BY` → `HAVING` → window functions → `QUALIFY` → `SELECT` →
# MAGIC `ORDER BY` → `LIMIT`. So `WHERE` cannot see a window function, and `QUALIFY` exists to filter on one.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- The two best products of every chapter
# MAGIC SELECT chapter, hs6, score
# MAGIC FROM opportunity
# MAGIC QUALIFY ROW_NUMBER() OVER (PARTITION BY chapter ORDER BY score DESC, hs6) <= 2
# MAGIC ORDER BY chapter, score DESC;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Window frames
# MAGIC
# MAGIC A frame says which neighbours count: `ROWS BETWEEN 2 PRECEDING AND CURRENT ROW` is an average over three rows. Without a frame, and with
# MAGIC `ORDER BY`, the default is `RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW`. `RANGE` takes **all rows with the same value** as one step,
# MAGIC which surprises people when there are ties.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT
# MAGIC   points,
# MAGIC   SUM(points) OVER (ORDER BY points) AS by_range,
# MAGIC   SUM(points) OVER (ORDER BY points ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS by_rows
# MAGIC FROM VALUES (1), (5), (5), (7) AS v(points);

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC The 80/20 question. For every **chapter**: how many of its products are enough to make 80 % of the chapter's saving? Take only
# MAGIC products with a positive saving, largest first. Columns: `chapter`, `products_needed`.
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC Calculate the running share **before** each product (frame: <code>UNBOUNDED PRECEDING AND 1 PRECEDING</code>). A product is needed as
# MAGIC long as the share before it is below 80 %. The first product has no rows before it, so mind the NULL.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 1
products_needed = """
SELECT chapter, 0 AS products_needed FROM opportunity GROUP BY chapter
"""

# COMMAND ----------

# CHECK 1
savings: dict[str, list[float]] = {}
for row in spark.table("opportunity").where("yearly_saving_eur > 0").collect():
    savings.setdefault(row["chapter"], []).append(row["yearly_saving_eur"])
right = {}
for chapter, values in savings.items():
    so_far, needed = 0.0, 0
    for value in sorted(values, reverse=True):
        if so_far >= 0.8 * sum(values):
            break
        so_far, needed = so_far + value, needed + 1
    right[chapter] = needed
found = {row["chapter"]: row["products_needed"] for row in spark.sql(products_needed).collect()}
assert set(found) == set(right), "every chapter with a saving, and no other"
assert found == right, {
    chapter: (found[chapter], right[chapter]) for chapter in right if found[chapter] != right[chapter]
}
print("Right! Chapter 61 needs", found["61"], "products.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Totals and subtotals in one pass
# MAGIC
# MAGIC `ROLLUP (sector, chapter)` gives the rows per chapter, the subtotals per sector and the grand total. `GROUPING(sector)` is 1 in a
# MAGIC total row. That is how you tell "all sectors" from "sector unknown". `CUBE` gives all combinations, and `GROUPING SETS` exactly those that you name.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT
# MAGIC   CASE WHEN GROUPING(sector) = 1 THEN 'All sectors' ELSE sector END AS sector_or_total,
# MAGIC   CASE WHEN GROUPING(chapter) = 1 THEN 'All chapters' ELSE chapter END AS chapter_or_total,
# MAGIC   ROUND(SUM(yearly_saving_eur) / 1e6, 1) AS saving_million
# MAGIC FROM chapters
# MAGIC GROUP BY ROLLUP (sector, chapter)
# MAGIC ORDER BY GROUPING(sector), sector, GROUPING(chapter), chapter;

# COMMAND ----------

# MAGIC %md
# MAGIC ## PIVOT: rows become columns

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT * FROM (SELECT partner, year, value_eur FROM imports WHERE hs6 = '610910' AND partner IN ('IN', 'BD', 'CN'))
# MAGIC PIVOT (ROUND(SUM(value_eur) / 1e6) FOR year IN (2023, 2024, 2025));

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC **Gaps and islands.** For how many years in a row did imports from India grow? For every product, find the longest streak of years in
# MAGIC which `value_eur` was higher than in the year before. Columns: `hs6`, `longest_streak` (0 if it never grew).
# MAGIC
# MAGIC <details><summary>Hint</summary>
# MAGIC 1. Mark every year: did it grow? 2. Give every streak a number: the number of years **without** growth so far. All years of one streak have
# MAGIC the same number. 3. Count the growing years per number, and take the maximum.
# MAGIC </details>

# COMMAND ----------

# YOUR TURN 2
longest_streak = """
SELECT DISTINCT hs6, 0 AS longest_streak FROM imports WHERE partner = 'IN'
"""

# COMMAND ----------

# CHECK 2
from itertools import pairwise

history: dict[str, list[tuple[int, float]]] = {}
for row in spark.table("imports").where("partner = 'IN'").collect():
    history.setdefault(row["hs6"], []).append((row["year"], row["value_eur"]))
right = {}
for hs6, years in history.items():
    values, best, streak = [value for _, value in sorted(years)], 0, 0
    for old, new in pairwise(values):
        streak = streak + 1 if new > old else 0
        best = max(best, streak)
    right[hs6] = best
found = {row["hs6"]: row["longest_streak"] for row in spark.sql(longest_streak).collect()}
assert found == right, [hs6 for hs6 in right if found.get(hs6) != right[hs6]][:5]
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Recursion: walk through a tree
# MAGIC
# MAGIC HS codes form a tree: chapter 61, heading 6109, product 610910, tariff line 61091000. A recursive query starts with one row (the anchor)
# MAGIC and repeats the second part until it brings no new rows.

# COMMAND ----------

# MAGIC %sql
# MAGIC WITH RECURSIVE nodes AS (
# MAGIC   SELECT DISTINCT LEFT(code, n) AS code, CASE WHEN n > 2 THEN LEFT(code, n - 2) END AS parent
# MAGIC   FROM tariffs LATERAL VIEW EXPLODE(ARRAY(2, 4, 6, 8)) AS n
# MAGIC   WHERE code LIKE '6109%'
# MAGIC ),
# MAGIC tree AS (
# MAGIC   SELECT code, 0 AS depth FROM nodes WHERE parent IS NULL
# MAGIC   UNION ALL
# MAGIC   SELECT n.code, t.depth + 1 FROM nodes AS n INNER JOIN tree AS t ON n.parent = t.code
# MAGIC )
# MAGIC SELECT CONCAT(REPEAT('  ', depth), code) AS node FROM tree ORDER BY code;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Arrays without exploding them
# MAGIC
# MAGIC `COLLECT_LIST` makes an array. `TRANSFORM`, `FILTER`, `EXISTS` and `AGGREGATE` calculate inside it. No row is multiplied, so there is no
# MAGIC extra shuffle.

# COMMAND ----------

# MAGIC %sql
# MAGIC WITH series AS (
# MAGIC   SELECT hs6, SORT_ARRAY(COLLECT_LIST(NAMED_STRUCT('year', year, 'value', value_eur))) AS years
# MAGIC   FROM imports WHERE partner = 'IN' AND hs6 LIKE '6109%' GROUP BY hs6
# MAGIC )
# MAGIC SELECT
# MAGIC   hs6,
# MAGIC   TRANSFORM(years, y -> CONCAT(y.year, ': ', ROUND(y.value / 1e6))) AS readable,
# MAGIC   EXISTS(years, y -> y.value > 5e8) AS ever_above_500_million,
# MAGIC   AGGREGATE(years, DOUBLE(0), (total, y) -> total + y.value) AS total
# MAGIC FROM series;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Pipe syntax: write it in the order in which you think
# MAGIC
# MAGIC The same engine and the same plan, but every step stands on its own line. It helps with long queries.

# COMMAND ----------

# MAGIC %sql
# MAGIC FROM opportunity
# MAGIC |> WHERE yearly_saving_eur > 0
# MAGIC |> AGGREGATE SUM(yearly_saving_eur) AS saving, COUNT(*) AS products GROUP BY chapter
# MAGIC |> WHERE products > 20
# MAGIC |> ORDER BY saving DESC
# MAGIC |> LIMIT 5;

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 3
# MAGIC
# MAGIC The duty falls in equal steps. Write **one recursive query** that returns the duty for the years 1 to 6 of a line that starts at 12 %, falls by the
# MAGIC same amount every year, and is free in year 6. Columns: `year`, `duty`. Year 1 has the first cut.
# MAGIC
# MAGIC (In the project this is `tradecore.staging`, with exact fractions, because the treaty has more kinds of steps.)

# COMMAND ----------

# YOUR TURN 3
steps = """
SELECT 1 AS year, 12.0 AS duty
"""

# COMMAND ----------

# CHECK 3
rows = [(row["year"], round(float(row["duty"]), 6)) for row in spark.sql(steps).collect()]
assert sorted(rows) == [(1, 10.0), (2, 8.0), (3, 6.0), (4, 4.0), (5, 2.0), (6, 0.0)]
assert "RECURSIVE" in steps.upper()
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Scripts: SQL with variables, loops and error handling
# MAGIC
# MAGIC A script runs on the warehouse as one unit. It fits small administrative work. For real programs, Python is easier to test.

# COMMAND ----------

# MAGIC %sql
# MAGIC BEGIN
# MAGIC   DECLARE checked INT DEFAULT 0;
# MAGIC   DECLARE worst STRING;
# MAGIC   FOR c AS SELECT chapter FROM chapters WHERE yearly_saving_eur > 5e7 DO
# MAGIC     SET checked = checked + 1;
# MAGIC   END FOR;
# MAGIC   IF checked = 0 THEN
# MAGIC     SET worst = 'no large chapter';
# MAGIC   ELSE
# MAGIC     SET worst = CONCAT(checked, ' chapters save more than 50 million euro');
# MAGIC   END IF;
# MAGIC   SELECT worst AS result;
# MAGIC END;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. What is the difference between `RANK`, `DENSE_RANK` and `ROW_NUMBER` when two products have the same score?
# MAGIC 2. `COUNT(*)`, `COUNT(column)`, `COUNT(DISTINCT column)`, `APPROX_COUNT_DISTINCT(column)`: which one is wrong, slow, or good enough?
# MAGIC 3. `NOT IN (subquery)` returns nothing if the subquery contains a NULL. Why? What do you write instead?
