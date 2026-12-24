"""Writes one gold table as a compressed CSV file, in exactly the format of ``data/marts``.

The repository takes the files from the volume as a pull request, so a person sees every number that changes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pyspark.sql import SparkSession
from tradecore.reference import write_csv

parser = argparse.ArgumentParser()
parser.add_argument("--table", required=True, help="catalog.schema.table")
parser.add_argument("--target", type=Path, required=True)
arguments = parser.parse_args()

spark = SparkSession.builder.getOrCreate()
name = arguments.table.rsplit(".", 1)[-1]
key = "chapter" if name == "chapter_summary" else "hs6"
rows = [row.asDict() for row in spark.table(arguments.table).orderBy(key).toLocalIterator()]
if not rows:
    raise SystemExit(f"{arguments.table} is empty, so nothing was exported.")
write_csv(arguments.target / f"{name}.csv.gz", rows)
print(f"{len(rows):,} rows -> {arguments.target / name}.csv.gz")
