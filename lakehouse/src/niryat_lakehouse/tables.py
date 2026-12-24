"""Names and schemas of the files that arrive, and where each table lives."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Feed:
    """One kind of file in the landing volume."""

    name: str
    format: str
    comment: str
    #: Everything arrives as text. Types are the job of the silver layer, where a bad value can be reported.
    columns: tuple[str, ...]
    #: Our own application may send new fields at any time. Official files should not change without anyone noticing.
    may_grow: bool = False

    @property
    def schema(self) -> str:
        return ", ".join(f"{column} STRING" for column in self.columns)


def _columns(names: str) -> tuple[str, ...]:
    return tuple(names.split())


TARIFF_LINES = Feed(
    "tariff_lines",
    "csv",
    "Tariff schedules of the India-EU agreement, one row per tariff line and side.",
    _columns(
        "line_id side code chapter heading hs6 description full_description base_rate staging source_doc source_page"
        " variant mfn_pct is_simple treatment free_from_year gsp_status gsp_section gsp_pct"
    ),
)
IMPORTS = Feed(
    "imports",
    "csv",
    "EU imports per product, supplier and year (Eurostat Comext).",
    _columns("hs6 partner year value_eur quantity_100kg"),
)
CHAPTERS = Feed("chapters", "csv", "The chapters of the Harmonized System.", _columns("chapter name sector"))
PRODUCT_NAMES = Feed(
    "product_names",
    "csv",
    "Everyday names of important products in English and Hindi.",
    _columns("hs6 name name_hi keywords"),
)
NOTES = Feed(
    "notes",
    "json",
    "Curated notes about the agreement, split into passages for search.",
    _columns("id note_id title heading text topics hs confidence"),
)
DOCUMENTS = Feed(
    "documents",
    "json",
    "The official documents that may be searched. The newest file is the whole list.",
    #: ``places`` names every article and annex that must arrive, and ``made_from`` the version of the text.
    _columns("id title short_title publisher version licence note link made_from places passages"),
)
PASSAGES = Feed(
    "passages",
    "json",
    "The text of the agreement and of the EU laws, split into articles and parts of annexes. One file per document.",
    _columns("id document_id short_title made_from place heading text topics hs page anchor link"),
)
EXPORTERS = Feed(
    "exporters",
    "json",
    "A snapshot of all accounts, once a day. A reference replaces the name and the email address.",
    _columns("user_ref state sector locale is_active taken_on"),
    may_grow=True,
)
ANSWERS = Feed(
    "answers",
    "json",
    "One event per answer of the assistant. It never contains the text of a question.",
    _columns(
        "event_id event_time user_ref product_code topics outcome language rating model input_tokens output_tokens"
        " cost_usd exported_at"
    ),
    may_grow=True,
)
FEEDS = (TARIFF_LINES, IMPORTS, CHAPTERS, PRODUCT_NAMES, NOTES, DOCUMENTS, PASSAGES, EXPORTERS, ANSWERS)

#: Tables that the shared SQL reads, with the layer that holds them.
LAYER_OF = {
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
#: Layer -> schema. On Databricks every developer gets schemas of their own, such as ``dev_asha_silver``.
SAME_NAME = {"bronze": "bronze", "silver": "silver", "gold": "gold"}


def qualify(sql: str, schemas: Mapping[str, str] = SAME_NAME) -> str:
    """``FROM opportunity`` becomes ``FROM gold.opportunity``. Names of CTEs stay as they are."""

    def full_name(match: re.Match[str]) -> str:
        keyword, table = match.groups()
        return f"{keyword} {schemas[LAYER_OF[table]]}.{table}" if table in LAYER_OF else match[0]

    return re.sub(r"\b(FROM|JOIN)\s+(\w+)\b", full_name, sql)


def gold_statements(schemas: Mapping[str, str] = SAME_NAME) -> list[tuple[str, str]]:
    """(table, SELECT) in build order, from the wheel or from a git clone."""
    from tradecore.marts import statements
    from tradecore.reference import data_dir

    packaged = Path(str(files("niryat_lakehouse"))) / "shared_sql"
    folder = packaged if packaged.is_dir() else data_dir() / "sql"
    return [(table, qualify(sql, schemas)) for table, sql in statements(folder)]
