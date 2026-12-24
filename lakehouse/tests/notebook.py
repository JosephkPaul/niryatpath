"""Runs a notebook in the source format of Databricks (``# COMMAND ----------``) on any Spark session.

An exercise is a cell that starts with ``# YOUR TURN 1`` and a later cell that starts with ``# CHECK 1``. The file with the
same name in ``labs/solutions`` holds ``# SOLUTION 1``. For every exercise we run the empty cell and expect the check to
fail, then the solution and expect it to pass. So a check that accepts everything cannot stay unnoticed.

Cells that start with ``# ONLY ON DATABRICKS`` are skipped, because open-source Spark cannot run them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

LABS = Path(__file__).parents[1] / "labs"
ONLY_DATABRICKS = ("# ONLY ON DATABRICKS", "-- ONLY ON DATABRICKS")


def cells(path: Path) -> list[tuple[str, str]]:
    """(language, code) of every cell."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Databricks notebook source\n"), path
    found = []
    for cell in text.removeprefix("# Databricks notebook source\n").split("# COMMAND ----------"):
        lines = cell.strip("\n").splitlines()
        if not any(line.strip() for line in lines):
            continue
        if lines[0].startswith("# MAGIC %"):
            language, _, rest = lines[0].removeprefix("# MAGIC %").partition(" ")
            body = [line.removeprefix("# MAGIC").removeprefix(" ") for line in lines[1:]]
            found.append((language, "\n".join([rest, *body])))
        else:
            found.append(("python", "\n".join(lines)))
    return found


def statements(sql: str) -> list[str]:
    """Statements end with a semicolon at the end of a line. A script (BEGIN ... END) is one statement."""
    without_comments = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    ).strip()
    if without_comments.upper().startswith("BEGIN"):
        return [without_comments.rstrip(";")]
    return [part.strip() for part in re.split(r";[ \t]*(?:\n|$)", without_comments) if part.strip()]


def solutions(path: Path) -> dict[str, str]:
    file = LABS / "solutions" / path.name
    marked = re.compile(r"# SOLUTION (\d+)")
    return (
        {found[1]: code for _, code in cells(file) if (found := marked.match(code))} if file.is_file() else {}
    )


def accepts(check: str, place: str, names: dict[str, Any]) -> bool:
    try:
        exec(compile(check, place, "exec"), names)  # noqa: S102 - our own notebooks
    except Exception:
        return False
    return True


def run(path: Path, spark: Any) -> int:
    """Runs every cell and returns the number of exercises."""

    def display(rows: Any) -> None:
        rows.limit(20).toPandas()

    names: dict[str, Any] = {"spark": spark, "display": display, "__name__": path.stem}
    solved, checked = solutions(path), 0
    for number, (language, code) in enumerate(cells(path)):
        place = f"{path.name}, cell {number}"
        if code.lstrip().startswith(ONLY_DATABRICKS):
            checked += "# CHECK " in code
            continue
        if language == "sql":
            for statement in statements(code):
                spark.sql(statement).collect()
        elif language == "python":
            check = re.match(r"# CHECK (\d+)", code)
            if check:
                if accepts(code, place, names):
                    raise AssertionError(f"{place}: the check accepts the empty exercise")
                exec(compile(solved[check[1]], f"solution {check[1]} of {path.name}", "exec"), names)  # noqa: S102
                checked += 1
            exec(compile(code, place, "exec"), names)  # noqa: S102
    assert checked == len(solved), "every solution needs a check"
    return checked
