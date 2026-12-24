"""What Genie demands of its agent, and what our agent must know. Needs no account."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

LAKEHOUSE = Path(__file__).parents[1]
BUNDLE = yaml.safe_load((LAKEHOUSE / "resources" / "genie.yml").read_text(encoding="utf-8"))
AGENT = BUNDLE["targets"]["dev"]["resources"]["genie_agents"]["trade_deal"]
DEFINITION = AGENT["definition"]
TABLES = DEFINITION["resources"]["tables"]


def _lists(value: Any) -> Iterator[list[dict[str, Any]]]:
    if isinstance(value, dict):
        for part in value.values():
            yield from _lists(part)
    elif isinstance(value, list):
        yield value
        for part in value:
            yield from _lists(part)


@pytest.mark.parametrize("key", ["id", "identifier", "column", "path"])
def test_every_list_is_sorted(key: str) -> None:
    """Genie refuses a definition with another order."""
    for entries in _lists(DEFINITION):
        if entries and key in entries[0] and not (key == "identifier" and "id" in entries[0]):
            names = [entry[key] for entry in entries]
            assert names == sorted(names)


def test_every_id_is_used_once() -> None:
    ids = re.findall(r"'id': '(\w+)'", str(DEFINITION))
    assert len(ids) == len(set(ids))
    assert all(re.fullmatch(r"[0-9a-f]{32}", id_) for id_ in ids)


def test_the_agent_knows_every_table_that_its_examples_read() -> None:
    known = {table["identifier"] for table in TABLES}
    known |= {function["identifier"] for function in DEFINITION["resources"]["sql_functions"]}
    for example in DEFINITION["instructions"]["example_question_sqls"]:
        assert set(re.findall(r"(?:FROM|JOIN) (\$\S+?)(?:\(|\s)", example["sql"])) <= known


def test_the_agent_says_that_the_agreement_is_not_in_force() -> None:
    assert "signed but NOT in force" in DEFINITION["instructions"]["text_instruction"]["content"]


@pytest.mark.spark
def test_the_agent_describes_only_columns_that_exist(lake: Any) -> None:
    for table in TABLES:
        layer, name = re.findall(r"schemas\.(\w+)\.name\}\.(\w+)", table["identifier"])[0]
        described = {column["column"] for column in table["column_configs"]}
        assert described <= set(lake.spark.table(f"{layer}.{name}").columns), name
