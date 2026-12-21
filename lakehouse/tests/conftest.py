from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pyspark.sql import SparkSession


@dataclass
class Lake:
    spark: SparkSession
    landing: Path
    warehouse: Path
    invented: dict[str, int]


@pytest.fixture(scope="session")
def lake(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Lake]:
    """All tables, built once from the real reference data and invented events."""
    pytest.importorskip("delta", reason="needs Spark, see lakehouse/README.md")
    from niryat_lakehouse import open_source
    from niryat_lakehouse.landing import write_invented_events, write_reference

    folder = tmp_path_factory.mktemp("lake")
    write_reference(folder / "landing")
    invented = write_invented_events(folder / "landing", days=8)
    spark = open_source.run(folder / "landing", folder / "warehouse")
    yield Lake(spark, folder / "landing", folder / "warehouse", invented)
    spark.stop()
