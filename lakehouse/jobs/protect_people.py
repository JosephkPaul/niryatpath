"""Hides references to persons, by tag instead of by table: a new table with such a column is protected by the next run.

An admin creates the tag once per account:
    CREATE GOVERNED TAG niryat_privacy DESCRIPTION 'Personal data in NiryatPath' VALUES ('person')
"""

from __future__ import annotations

import argparse

from pyspark.sql import SparkSession

TAG, VALUE, COLUMN = "niryat_privacy", "person", "user_ref"

parser = argparse.ArgumentParser()
parser.add_argument("--catalog", required=True)
parser.add_argument("--schema", required=True)
parser.add_argument("--readers", default="", help="group of the account that may see the references")
parser.add_argument(
    "--policy",
    choices=["required", "skip"],
    default="required",
    help="skip: only for a copy with invented people, if nobody has created the tag in the account",
)
arguments = parser.parse_args()
schema = f"`{arguments.catalog}`.`{arguments.schema}`"
spark = SparkSession.builder.getOrCreate()

spark.sql(f"""
    CREATE OR REPLACE FUNCTION {schema}.hide_reference(reference STRING) RETURNS STRING
    COMMENT 'The same person keeps the same short code, but nobody can link it to an account.'
    RETURN CONCAT('person-', LEFT(SHA2(CONCAT(reference, '{arguments.catalog}'), 256), 8))
""")

without_tag = spark.sql(
    f"""
    SELECT t.table_name, t.table_type
    FROM `{arguments.catalog}`.information_schema.columns AS c
    INNER JOIN `{arguments.catalog}`.information_schema.tables AS t USING (table_schema, table_name)
    LEFT ANTI JOIN `{arguments.catalog}`.information_schema.column_tags AS g
      ON g.schema_name = c.table_schema AND g.table_name = c.table_name
      AND g.column_name = c.column_name AND g.tag_name = '{TAG}'
    WHERE c.table_schema = :schema AND c.column_name = '{COLUMN}'
    """,
    args={"schema": arguments.schema},
).collect()
KINDS = {"STREAMING_TABLE": "STREAMING TABLE", "MATERIALIZED_VIEW": "MATERIALIZED VIEW", "VIEW": "VIEW"}
for table in without_tag:
    kind = KINDS.get(table["table_type"], "TABLE")
    name = f"{schema}.`{table['table_name']}`"
    spark.sql(f"ALTER {kind} {name} ALTER COLUMN {COLUMN} SET TAGS ('{TAG}' = '{VALUE}')")
    print(f"{table['table_name']} has the tag now.")

# The owner of the pipeline sees the reference, because it joins tables on it, and so does the group in --readers, if there
# is one. Everyone else sees the code. Unity Catalog knows only groups of the account, not "admins" of a workspace.
owner = spark.sql("SELECT current_user()").first()[0]
may_see = ", ".join(f"`{name}`" for name in (arguments.readers, owner) if name)
if arguments.policy == "skip":
    print(
        f"NO policy protects {schema}. The columns are marked, and everyone who may read the tables sees them."
    )
else:
    spark.sql(f"""
        CREATE OR REPLACE POLICY hide_people ON SCHEMA {schema}
        COMMENT 'Hides references to persons'
        COLUMN MASK {schema}.hide_reference
        TO `account users` EXCEPT {may_see}
        FOR TABLES
        MATCH COLUMNS has_tag_value('{TAG}', '{VALUE}') AS reference
        ON COLUMN reference
    """)
    print(f"The policy protects {schema}.")
