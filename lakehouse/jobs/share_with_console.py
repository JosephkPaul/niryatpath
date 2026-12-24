"""Lets the console read its three tables, and nothing else.

A job does this after the first run of the pipeline. If the app itself named the tables, the first deployment would
fail, because the tables do not exist yet.
"""

from __future__ import annotations

import argparse
import re

from pyspark.sql import SparkSession

TABLES = ("opportunity", "chapter_summary", "product_names")

parser = argparse.ArgumentParser()
parser.add_argument("--catalog", required=True)
parser.add_argument("--schema", required=True)
parser.add_argument("--reader", required=True, help="client id of the service principal of the app")
arguments = parser.parse_args()
if not re.fullmatch(r"[0-9a-f-]{36}", arguments.reader):
    raise SystemExit(f"{arguments.reader!r} is not the id of a service principal.")

spark = SparkSession.builder.getOrCreate()
schema = f"`{arguments.catalog}`.`{arguments.schema}`"
spark.sql(f"GRANT USE CATALOG ON CATALOG `{arguments.catalog}` TO `{arguments.reader}`")
spark.sql(f"GRANT USE SCHEMA ON SCHEMA {schema} TO `{arguments.reader}`")
for table in TABLES:
    spark.sql(f"GRANT SELECT ON TABLE {schema}.{table} TO `{arguments.reader}`")
print(f"The console may read {', '.join(TABLES)}.")
