"""Loads the published data files into the ``ref_`` tables."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession
from tradecore.knowledge import load_passages
from tradecore.naming import load_products
from tradecore.reference import data_dir, load_lines, read_csv

from niryat_api.database.base import Base
from niryat_api.database.models import (
    CatalogueProduct,
    DataRelease,
    KnowledgePassage,
    Opportunity,
    TariffLine,
)

log = structlog.get_logger()
Row = dict[str, Any]


@dataclass(frozen=True)
class Dataset:
    name: str
    model: type[Base]
    files: tuple[str, ...]
    rows: Callable[[], Iterable[Row]]


def _number(text: str) -> float | None:
    return float(text) if text else None


def _tariff_lines() -> Iterable[Row]:
    for side in ("EU", "IN"):
        for line in load_lines(side):
            yield {
                "line_id": line["line_id"],
                "side": side,
                "code": line["code"],
                "chapter": line["chapter"],
                "hs6": line["hs6"],
                "description": line["description"],
                "full_description": line["full_description"],
                "base_rate": line["base_rate"],
                "staging": line["staging"],
                "mfn_pct": _number(line["mfn_pct"]),
                "treatment": line["treatment"],
                "free_from_year": int(line["free_from_year"]) if line["free_from_year"] else None,
                "gsp_status": line.get("gsp_status"),
                "gsp_pct": _number(line.get("gsp_pct") or ""),
                "source_doc": line["source_doc"],
                "source_page": int(line["source_page"]),
            }


_WHOLE_NUMBERS = {"trade_year", "overall_rank", "chapter_rank", "quota_lines"}
_TEXTS = {"hs6", "chapter", "top_rival"}


def _opportunities() -> Iterable[Row]:
    columns = {column.name for column in Opportunity.__table__.columns}
    for row in read_csv(data_dir() / "marts" / "opportunity.csv.gz"):
        clean: Row = {}
        for key, value in row.items():
            if key not in columns:
                continue
            if key in _TEXTS:
                clean[key] = value or None
            elif key == "is_simple":
                clean[key] = value in ("1", "true", "True")
            else:
                number = _number(value)
                clean[key] = int(number) if number is not None and key in _WHOLE_NUMBERS else number
        yield clean


def _passages() -> Iterable[Row]:
    for passage in load_passages():
        yield {**passage.model_dump(mode="json"), "content_hash": passage.content_hash}


DATASETS = (
    Dataset(
        "tariffs",
        TariffLine,
        ("reference/tariff_lines_eu.csv.gz", "reference/tariff_lines_in.csv.gz"),
        _tariff_lines,
    ),
    Dataset(
        "products",
        CatalogueProduct,
        ("reference/tariff_lines_eu.csv.gz", "knowledge/product_names.csv"),
        lambda: (asdict(product) for product in load_products()),
    ),
    Dataset("opportunities", Opportunity, ("marts/opportunity.csv.gz",), _opportunities),
    Dataset("knowledge", KnowledgePassage, ("knowledge/*.md", "knowledge/compliance.yaml"), _passages),
)


def _version(files: tuple[str, ...], root: Path) -> str:
    digest = hashlib.sha256()
    for pattern in files:
        for path in sorted(root.glob(pattern)):
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


async def load_reference(session: AsyncSession, *, force: bool = False) -> dict[str, int]:
    """Replace every dataset whose files changed. Runs in the caller's transaction, so readers never see a gap."""
    loaded: dict[str, int] = {}
    root = data_dir()
    for dataset in DATASETS:
        version = _version(dataset.files, root)
        current = await session.get(DataRelease, dataset.name)
        if current and current.version == version and not force:
            continue
        rows = list(dataset.rows())
        await session.execute(delete(dataset.model))
        await session.execute(insert(dataset.model), rows)
        await session.merge(DataRelease(name=dataset.name, version=version, rows=len(rows)))
        loaded[dataset.name] = len(rows)
        log.info("reference_loaded", dataset=dataset.name, rows=len(rows))
    return loaded
