"""``niryat-lakehouse landing``, ``niryat-lakehouse documents``, ``niryat-lakehouse run`` and ``niryat-lakehouse sql``."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(prog="niryat-lakehouse", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    landing = commands.add_parser("landing", help="write the files that the lakehouse ingests")
    landing.add_argument("target", type=Path)
    pdfs = commands.add_parser("documents", help="collect the official PDF files that Genie may read")
    pdfs.add_argument("target", type=Path)
    run = commands.add_parser("run", help="build all tables with open-source Spark and Delta Lake")
    run.add_argument("--landing", type=Path, required=True)
    run.add_argument("--warehouse", type=Path, required=True)
    sql = commands.add_parser("sql", help="run one SQL statement on the tables")
    sql.add_argument("statement")
    sql.add_argument("--warehouse", type=Path, required=True)
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if arguments.command == "landing":
        from tradecore.library import load_document_passages, load_documents, shared_dir

        from niryat_lakehouse.landing import write_invented_events, write_library, write_reference

        print(write_reference(arguments.target), "reference files")
        shared = shared_dir()
        texts = load_document_passages(shared) if shared else ()
        print(write_library(arguments.target, load_documents(), texts), "official documents with their text")
        print(write_invented_events(arguments.target))
        volume = "dbfs:/Volumes/workspace/dev_<your name>_bronze/landing"
        print(
            f"\nSend them to Databricks:\n  databricks fs cp -r {arguments.target.as_posix()} {volume} --overwrite"
        )
    elif arguments.command == "documents":
        from tradecore.library import load_documents, shared_dir

        from niryat_lakehouse.landing import copy_documents

        shared = shared_dir()
        if shared is None:
            raise SystemExit("There are no documents yet. Run: tradecore library fetch")
        copied, too_long = copy_documents(arguments.target, load_documents(), shared)
        print("Copied:", *copied, sep="\n  ")
        print("Too long for Genie:", *too_long, sep="\n  ")
    elif arguments.command == "run":
        from niryat_lakehouse import open_source

        spark = open_source.run(arguments.landing, arguments.warehouse)
        for schema in open_source.SCHEMAS:
            for table in spark.catalog.listTables(schema):
                print(f"{spark.table(f'{schema}.{table.name}').count():>8,}  {schema}.{table.name}")
    else:
        from niryat_lakehouse import open_source

        open_source.session(arguments.warehouse).sql(arguments.statement).show(50, truncate=60)


if __name__ == "__main__":
    main()
