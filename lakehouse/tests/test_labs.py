"""Runs every lab on open-source Spark, without the cells that only Databricks can run. Those are checked for syntax."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from notebook import LABS, cells, run, solutions

if TYPE_CHECKING:
    from conftest import Lake

NOTEBOOKS = sorted(LABS.glob("*.py"))


@pytest.mark.parametrize(
    "path", [*NOTEBOOKS, *sorted((LABS / "solutions").glob("*.py"))], ids=lambda path: path.stem
)
def test_every_cell_is_valid_python_or_text(path: Path) -> None:
    for number, (language, code) in enumerate(cells(path)):
        assert language in {"md", "sql", "python", "pip"}, language
        if language == "python":
            compile(code, f"{path.name}, cell {number}", "exec")


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda path: path.stem)
def test_every_exercise_has_a_check_and_a_solution(path: Path) -> None:
    code = "\n".join(code for language, code in cells(path) if language == "python")
    tasks = {str(number) for number in range(1, code.count("# YOUR TURN ") + 1)}
    assert tasks, "a lab without an exercise is only a text"
    assert all(f"# YOUR TURN {number}" in code and f"# CHECK {number}" in code for number in tasks)
    assert set(solutions(path)) == tasks


@pytest.mark.spark
@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda path: path.stem)
def test_the_lab_runs_and_its_checks_are_strict(path: Path, lake: Lake) -> None:
    assert run(path, lake.spark) > 0
