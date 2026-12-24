# Databricks notebook source
# MAGIC %md
# MAGIC # 9. Governance: who may see what, and why
# MAGIC
# MAGIC **You learn:** grants, tags, masks and row filters, policies by tag, lineage and audit, Delta Sharing and federation.
# MAGIC **Exam topics:** Data security and compliance, Data governance, Data sharing and federation.
# MAGIC **Time:** about 75 minutes. Most cells need a workspace, because Unity Catalog does this work.
# MAGIC
# MAGIC Unity Catalog has three levels: `catalog.schema.table`. Rights go down: a right on a schema holds for every table in it, also for tables that come later. To read
# MAGIC a table, a person needs `USE CATALOG`, `USE SCHEMA` **and** `SELECT`. If one is missing, the table is not even visible.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

mine = practice(spark, "governance")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Grants
# MAGIC
# MAGIC Give rights to **groups**, never to persons. Give them on the schema, so that nobody has to think about it for every new table. In this project
# MAGIC `resources/storage.yml` does it: everybody may read gold, and only the pipeline reads bronze and silver.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC CREATE TABLE prices AS SELECT * FROM VALUES
# MAGIC   ('Asha Textiles', 'asha@example.com', 'Tamil Nadu', 4.20),
# MAGIC   ('Konkan Seafood', 'office@example.org', 'Goa', 9.80) AS v(company, email, state, price_eur);
# MAGIC GRANT SELECT ON TABLE prices TO `account users`;
# MAGIC SHOW GRANTS ON TABLE prices;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Hide a column, hide a row
# MAGIC
# MAGIC A **column mask** is a function that gets the value and returns what the reader may see. A **row filter** is a function that returns true or false. Both are normal SQL functions, so
# MAGIC you can test them before they protect anything.
# MAGIC
# MAGIC ### Your turn 1
# MAGIC
# MAGIC Write the function `mask_email(email STRING)`. It keeps the first letter and the domain: `asha@example.com` becomes `a***@example.com`. A value without `@` becomes `***`, and NULL stays
# MAGIC NULL.

# COMMAND ----------

# YOUR TURN 1
mask_email = """
CREATE OR REPLACE FUNCTION mask_email(email STRING) RETURNS STRING
RETURN email
"""

# COMMAND ----------

# CHECK 1
spark.sql(mask_email)
seen = spark.sql(
    "SELECT mask_email('asha@example.com'), mask_email('x@y.in'), mask_email('nothing'), mask_email(NULL)"
).first()
assert tuple(seen) == ("a***@example.com", "x***@y.in", "***", None), tuple(seen)
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC Now it protects the column. Real masks ask who is reading: `CASE WHEN is_account_group_member('admins') THEN email ELSE ... END`.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC ALTER TABLE prices ALTER COLUMN email SET MASK mask_email;
# MAGIC SELECT * FROM prices;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Policies by tag: protect columns that do not exist yet
# MAGIC
# MAGIC A mask per table does not scale, because somebody will forget the next table. With **attribute-based access control** you tag the column, and one policy on the schema
# MAGIC protects every column with that tag. `jobs/protect_people.py` does it for `user_ref`. Your own copy leaves it out, because only an admin of the account can create the tag
# MAGIC (`privacy_policy` in `databricks.yml`). Read it now. It has three details that matter:
# MAGIC
# MAGIC 1. The mask gives the **same** code for the same person, so counting persons still works.
# MAGIC 2. The owner of the pipeline is an exception, because the pipeline joins tables on this column.
# MAGIC 3. It looks for new tables with such a column at every run.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS (after niryat-govern with the policy, otherwise the result is empty)
# MAGIC SELECT schema_name, table_name, column_name, tag_name, tag_value
# MAGIC FROM information_schema.column_tags
# MAGIC WHERE tag_name = 'niryat_privacy';

# COMMAND ----------

# MAGIC %md
# MAGIC ## Lineage and audit
# MAGIC
# MAGIC Unity Catalog records which table was made from which, down to the column. Open `gold.opportunity` in the Catalog Explorer and look at its lineage. The system tables
# MAGIC hold the same as data:

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC SELECT DISTINCT source_table_full_name, target_table_full_name
# MAGIC FROM system.access.table_lineage
# MAGIC WHERE target_table_full_name LIKE '%opportunity' AND source_table_full_name IS NOT NULL;
# MAGIC SELECT event_time, user_identity.email, action_name, request_params
# MAGIC FROM system.access.audit
# MAGIC WHERE service_name = 'unityCatalog' AND event_date >= CURRENT_DATE() - INTERVAL 7 DAYS
# MAGIC ORDER BY event_time DESC
# MAGIC LIMIT 20;

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 2
# MAGIC
# MAGIC The Digital Personal Data Protection Act of India and the GDPR both give a person the right to be forgotten. A Delta table remembers old versions, so a `DELETE` alone is not enough. Put
# MAGIC the steps in the right order (a list of their letters):
# MAGIC
# MAGIC * `A` `VACUUM` the table after the retention time, so that old files disappear
# MAGIC * `B` `DELETE FROM silver.exporters WHERE user_ref = …`
# MAGIC * `C` `REORG TABLE … APPLY (PURGE)`, because a deletion vector only hides the row inside the file
# MAGIC * `D` delete the person's rows from the files in bronze and in the landing volume, or the next full refresh brings them back

# COMMAND ----------

# YOUR TURN 2
order = ["?"]

# COMMAND ----------

# CHECK 2
import hashlib

answer = hashlib.sha256("".join(order).encode()).hexdigest()[:8]
assert answer in {"503bca77", "ecf540b9"}, "Think about what brings the row back, and about what hides it."
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Sharing and federation
# MAGIC
# MAGIC * **Delta Sharing** gives other companies read access to your tables without a copy. They may use Databricks, or only pandas. In our case: a chamber of commerce that wants
# MAGIC   `gold.opportunity`.
# MAGIC * **Lakehouse Federation** is the other direction: query a foreign database (such as our PostgreSQL) as if it were a catalog, without loading it.
# MAGIC * **Clean rooms** let two companies calculate on joined data, and neither sees the rows of the other.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS (needs an admin; replace gold with your own schema)
# MAGIC CREATE SHARE IF NOT EXISTS niryat_markets COMMENT 'Products that gain from the India-EU agreement';
# MAGIC ALTER SHARE niryat_markets ADD TABLE gold.opportunity WITH HISTORY;
# MAGIC DESCRIBE SHARE niryat_markets;
# MAGIC DROP SHARE niryat_markets;

# COMMAND ----------

# MAGIC %md
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. What is the difference between `MANAGE`, `ALL PRIVILEGES` and being the owner?
# MAGIC 2. A dynamic view, a column mask, or a policy by tag: when do you take which?
# MAGIC 3. Why should a service principal own production tables, and not a person?
