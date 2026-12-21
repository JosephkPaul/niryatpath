"""Needs no Spark."""

from pathlib import Path

from niryat_lakehouse.landing import write_invented_events
from niryat_lakehouse.tables import SCHEMA_OF, gold_statements, qualify


def test_only_known_tables_get_a_schema() -> None:
    sql = "WITH world AS (SELECT * FROM eu_imports_hs6) SELECT * FROM world JOIN opportunity AS o USING (hs6)"
    expected = "WITH world AS (SELECT * FROM silver.eu_imports_hs6) SELECT * FROM world JOIN gold.opportunity AS o USING (hs6)"
    assert qualify(sql) == expected


def test_gold_tables_are_built_in_order() -> None:
    names = [table for table, _ in gold_statements()]
    assert names == [table for table, schema in SCHEMA_OF.items() if schema == "gold"]


def test_invented_events_are_the_same_every_time(tmp_path: Path) -> None:
    first = write_invented_events(tmp_path / "a", days=3)
    assert write_invented_events(tmp_path / "b", days=3) == first
    one, two = (sorted((tmp_path / name).rglob("*.gz")) for name in "ab")
    assert [path.name for path in one] == [path.name for path in two]
