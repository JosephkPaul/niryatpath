"""Names and schemas of the files that arrive, and where each table lives."""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Feed:
    """One kind of file in the landing volume."""

    name: str
    format: str
    #: Everything arrives as text. Types are the job of the silver layer, where a bad value can be reported.
    columns: tuple[str, ...]

    @property
    def schema(self) -> str:
        return ", ".join(f"{column} STRING" for column in self.columns)


TARIFF_LINES = Feed(
    "tariff_lines",
    "csv",
    tuple(
        (
            "line_id side code chapter heading hs6 description full_description base_rate staging source_doc"
            " source_page variant mfn_pct is_simple treatment free_from_year gsp_status gsp_section gsp_pct"
        ).split()
    ),
)
IMPORTS = Feed("imports", "csv", ("hs6", "partner", "year", "value_eur", "quantity_100kg"))
CHAPTERS = Feed("chapters", "csv", ("chapter", "name", "sector"))
EXPORTERS = Feed("exporters", "json", ("user_ref", "state", "sector", "locale", "is_active", "taken_on"))
ANSWERS = Feed(
    "answers",
    "json",
    (
        "event_id",
        "event_time",
        "user_ref",
        "product_code",
        "topics",
        "outcome",
        "language",
        "rating",
        "model",
        "input_tokens",
        "output_tokens",
        "cost_usd",
        "exported_at",
    ),
)
FEEDS = (TARIFF_LINES, IMPORTS, CHAPTERS, EXPORTERS, ANSWERS)

#: Tables that the shared SQL reads, with the schema that holds them.
SCHEMA_OF = {
    "tariff_lines_eu": "silver",
    "eu_imports_hs6": "silver",
    "hs_chapters": "silver",
    "staging_curve": "silver",
    "duty_timeline": "gold",
    "product_duty": "gold",
    "trade_position": "gold",
    "opportunity": "gold",
    "chapter_summary": "gold",
}


def qualify(sql: str) -> str:
    """``FROM opportunity`` becomes ``FROM gold.opportunity``. Names of CTEs stay as they are."""

    def full_name(match: re.Match[str]) -> str:
        keyword, table = match.groups()
        return f"{keyword} {SCHEMA_OF[table]}.{table}" if table in SCHEMA_OF else match[0]

    return re.sub(r"\b(FROM|JOIN)\s+(\w+)\b", full_name, sql)


def gold_statements() -> list[tuple[str, str]]:
    """(table, SELECT) in build order, from the wheel or from a git clone."""
    from tradecore.marts import statements
    from tradecore.reference import data_dir

    packaged = Path(str(files("niryat_lakehouse"))) / "shared_sql"
    folder = packaged if packaged.is_dir() else data_dir() / "sql"
    return [(table, qualify(sql)) for table, sql in statements(folder)]
