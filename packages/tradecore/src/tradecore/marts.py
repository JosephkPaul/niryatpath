"""Builds the analytical tables from the SQL files in ``data/sql``.

The SQL is written once, in the Databricks dialect. Here DuckDB runs it after sqlglot translates it; in the
lakehouse Spark runs the same files unchanged. A parity test keeps the two engines in agreement.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tradecore import reference
from tradecore.staging import remaining_share

if TYPE_CHECKING:
    import duckdb

YEARS = 11
TEXT_COLUMNS = ("code", "hs6", "heading", "chapter", "base_rate", "free_from_year")
INPUTS = {
    "tariff_lines_eu": reference.EU_LINES,
    "eu_imports_hs6": reference.TRADE,
    "hs_chapters": "hs_chapters.csv",
}


def staging_curve(categories: list[str], years: int = YEARS) -> Iterator[dict[str, Any]]:
    """The share of the duty that remains in each agreement year, as an exact fraction.

    Quota and excluded lines keep the full duty: we never promise a saving that depends on an open quota.
    """
    for category in categories:
        for year in range(1, years + 1):
            share = remaining_share(category, year)
            share = Fraction(1) if share is None else share
            yield {
                "staging": category,
                "agreement_year": year,
                "remaining_num": share.numerator,
                "remaining_den": share.denominator,
            }


def statements(folder: Path) -> list[tuple[str, str]]:
    """(table name, SQL) in build order: ``01_duty_timeline.sql`` creates ``duty_timeline``."""
    found = []
    for path in sorted(folder.glob("[0-9][0-9]_*.sql")):
        found.append((re.sub(r"^\d+_", "", path.stem), path.read_text(encoding="utf-8")))
    return found


def connect(data: Path) -> duckdb.DuckDBPyConnection:
    """Load the reference files into an in-memory DuckDB database."""
    import duckdb

    db = duckdb.connect()
    for table, name in INPUTS.items():
        path = (data / "reference" / name).as_posix()
        header = db.read_csv(path, all_varchar=True, sample_size=1).columns
        # Product codes start with zeros ("0306"), so they must never be read as numbers.
        types = ", ".join(f"'{c}': 'VARCHAR'" for c in TEXT_COLUMNS if c in header)
        db.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv('{path}', types = {{{types}}})")  # noqa: S608
    categories = [
        row[0] for row in db.execute("SELECT DISTINCT staging FROM tariff_lines_eu ORDER BY 1").fetchall()
    ]
    db.execute(
        "CREATE TABLE staging_curve (staging VARCHAR, agreement_year INT, remaining_num BIGINT, remaining_den BIGINT)"
    )
    curve = [list(row.values()) for row in staging_curve(categories)]
    db.executemany("INSERT INTO staging_curve VALUES (?, ?, ?, ?)", curve)
    return db


def build(data: Path) -> dict[str, int]:
    """Run every statement and export the tables that the applications read."""
    import sqlglot

    db = connect(data)
    target = data / "marts"
    target.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for table, sql in statements(data / "sql"):
        translated = sqlglot.transpile(sql, read="databricks", write="duckdb")[0]
        db.execute(f"CREATE TABLE {table} AS {translated}")
        counts[table] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]  # noqa: S608
    for table in ("product_duty", "opportunity", "chapter_summary"):
        result = db.execute(f"SELECT * FROM {table} ORDER BY 1")  # noqa: S608
        names = [column[0] for column in result.description or []]
        rows = (dict(zip(names, row, strict=True)) for row in result.fetchall())
        reference.write_csv(target / f"{table}.csv.gz", rows)
    return counts
