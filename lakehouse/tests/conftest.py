from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from tradecore.library import DocumentPassage, load_document_passages, load_documents, shared_dir

if TYPE_CHECKING:
    from pyspark.sql import SparkSession


@dataclass
class Lake:
    spark: SparkSession
    landing: Path
    warehouse: Path
    invented: dict[str, int]
    texts: tuple[DocumentPassage, ...]


def official_passages() -> tuple[DocumentPassage, ...]:
    """The real texts if they are on this computer, otherwise two invented passages per document."""
    shared = shared_dir()
    if real := load_document_passages(shared) if shared else ():
        return real
    return tuple(
        DocumentPassage(
            id=f"{document.id}/{part}",
            document_id=document.id,
            place="Article 1, page 3" if part == 1 else "Annex",
            heading=f"Heading {part}",
            text=f'Text {part} of {document.id}, with a "quote"\nand a second line.',
            topics=["duty"],
            hs=["*"],
            page=3 if part == 1 else None,
        )
        for document in load_documents()
        if document.is_searched
        for part in (1, 2)
    )


@pytest.fixture(scope="session")
def lake(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Lake]:
    """All tables, built once from the real reference data and invented events."""
    pytest.importorskip("delta", reason="needs Spark, see lakehouse/README.md")
    from niryat_lakehouse import open_source
    from niryat_lakehouse.landing import write_invented_events, write_library, write_reference

    folder = tmp_path_factory.mktemp("lake")
    write_reference(folder / "landing")
    texts = official_passages()
    write_library(folder / "landing", load_documents(), texts)
    invented = write_invented_events(folder / "landing", days=8)
    spark = open_source.run(folder / "landing", folder / "warehouse")
    yield Lake(spark, folder / "landing", folder / "warehouse", invented, texts)
    spark.stop()
