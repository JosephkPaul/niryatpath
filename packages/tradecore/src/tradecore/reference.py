"""Builds and loads ``data/reference``: the facts every service starts from.

The files are small, versioned with the code and reproducible from the official sources, so a fresh clone
runs without downloading the 3,761 pages of treaty PDFs. Rebuild them with ``tradecore build-reference``.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from tradecore.duty import parse_duty
from tradecore.gsp import (
    CLOTHING_AND_TEXTILES,
    GspEntry,
    current_rate,
    find_entry,
    parse_annex_v,
    reduced_rate,
)
from tradecore.gsp_older import older_share, parse_groups, read_correlation
from tradecore.schedules import ScheduleLine, parse_eu_schedule, parse_india_schedule
from tradecore.staging import describe

EU_LINES = "tariff_lines_eu.csv.gz"
IN_LINES = "tariff_lines_in.csv.gz"
GSP = "gsp_annex_v.csv"
GSP_OLDER = "gsp_older_rates.csv"
RULES = "origin_rules.json"
TRADE = "eu_imports_hs6.csv.gz"
FX = "fx_rates.csv"

#: Documents in data/library that these files are made from. The first part of the EU's schedule begins on page 52.
_EU_SCHEDULE = {"fta-eu-tariffs-1": 52, "fta-eu-tariffs-2": 1, "fta-eu-tariffs-3": 1}
_INDIA_SCHEDULE = ("fta-india-tariffs-1", "fta-india-tariffs-2")
_ORIGIN_RULES = "fta-origin-rules"
_GSP_LAW, _OLDER_GSP_LAW, _CODES_OF_1996 = "eu-gsp-2012", "eu-gsp-1998", "un-hs-correlation"
DOCUMENTS = frozenset(
    (*_EU_SCHEDULE, *_INDIA_SCHEDULE, _ORIGIN_RULES, _GSP_LAW, _OLDER_GSP_LAW, _CODES_OF_1996)
)


def data_dir() -> Path:
    """``TRADECORE_DATA`` wins (containers); otherwise look for ``data/`` above this file (a git clone)."""
    if configured := os.environ.get("TRADECORE_DATA"):
        return Path(configured)
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "reference").is_dir():
            return parent / "data"
    raise FileNotFoundError("Set TRADECORE_DATA to the folder that contains reference/.")


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    """Write rows, gzipped when the name ends in .gz. The gzip header is fixed so builds are reproducible."""
    buffer = io.StringIO(newline="")
    writer: csv.DictWriter[str] | None = None
    count = 0
    for row in rows:
        if writer is None:
            writer = csv.DictWriter(buffer, fieldnames=list(row), lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
        count += 1
    content = buffer.getvalue().encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(content, compresslevel=9, mtime=0) if path.suffix == ".gz" else content)
    return count


def read_csv(path: Path) -> Iterator[dict[str, str]]:
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    yield from csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))


def enrich(line: ScheduleLine, gsp: Sequence[GspEntry]) -> dict[str, Any]:
    """Add typed columns, so that SQL never has to understand duty expressions."""
    duty, staging = parse_duty(line.base_rate), describe(line.staging)
    row = {
        "line_id": f"{line.side}-{line.code}" + (f"-{line.variant}" if line.variant > 1 else ""),
        **asdict(line),
        "mfn_pct": duty.ad_valorem,
        "is_simple": int(duty.is_simple),
        "treatment": staging.treatment.value,
        "free_from_year": staging.free_from_year or "",
    }
    if line.side == "EU":
        rate = current_rate(gsp, line.code, duty)
        row |= {
            "gsp_status": rate.status.value,
            "gsp_section": rate.section or "",
            "gsp_pct": rate.duty.ad_valorem,
        }
    return row


def _parse_eu(files: Mapping[str, Path]) -> list[ScheduleLine]:
    return list(parse_eu_schedule([(files[name], first_page) for name, first_page in _EU_SCHEDULE.items()]))


def _parse_india(files: Mapping[str, Path]) -> list[ScheduleLine]:
    return list(parse_india_schedule([files[name] for name in _INDIA_SCHEDULE]))


def _parse_rules(files: Mapping[str, Path]) -> list[dict[str, Any]]:
    from tradecore.psr import parse_psr

    return [rule.as_dict() for rule in parse_psr(files[_ORIGIN_RULES])]


def _older_rates(
    files: Mapping[str, Path], lines: Iterable[ScheduleLine], gsp: Sequence[GspEntry]
) -> list[GspEntry]:
    """Lines where an older GSP rate is lower than the standard cut of 3.5 percentage points."""
    groups = list(parse_groups(files[_OLDER_GSP_LAW]))
    correlation = read_correlation(files[_CODES_OF_1996])
    found: dict[str, GspEntry] = {}
    for line in lines:
        entry = find_entry(gsp, line.code)
        if entry is None or not entry.sensitive or entry.section in CLOTHING_AND_TEXTILES:
            continue
        older = older_share(line.code, correlation, groups)
        rate = parse_duty(line.base_rate).ad_valorem
        if older is None or rate * older.share >= reduced_rate(entry, rate):
            continue
        found[line.code] = GspEntry(
            entry.section, line.code, line.code, True, older_share=older.share, older_is_sure=older.is_sure
        )
    return list(found.values())


def _older_row(entry: GspEntry) -> dict[str, Any]:
    return {
        "code": entry.low,
        "section": entry.section,
        "share": entry.older_share,
        "is_sure": entry.older_is_sure,
    }


def build(files: Mapping[str, Path], target: Path) -> dict[str, int]:
    """Parse the official documents and write the reference files. ``files`` has the path of each of ``DOCUMENTS``.

    The three parsers of the treaty run in parallel processes.
    """
    with ProcessPoolExecutor(max_workers=3) as pool:
        eu = pool.submit(_parse_eu, files)
        india = pool.submit(_parse_india, files)
        rules = pool.submit(_parse_rules, files)
        gsp = list(parse_annex_v(files[_GSP_LAW]))
        older = _older_rates(files, eu.result(), gsp)
        annex_columns = ("section", "low", "high", "sensitive", "partial")
        by_chapter: dict[str, list[GspEntry]] = {}
        for entry in (*gsp, *older):
            by_chapter.setdefault(entry.low[:2], []).append(entry)
        counts = {
            GSP: write_csv(target / GSP, ({name: getattr(e, name) for name in annex_columns} for e in gsp)),
            GSP_OLDER: write_csv(target / GSP_OLDER, map(_older_row, older)),
            EU_LINES: write_csv(
                target / EU_LINES, (enrich(line, by_chapter.get(line.code[:2], [])) for line in eu.result())
            ),
            IN_LINES: write_csv(target / IN_LINES, (enrich(line, gsp) for line in india.result())),
            RULES: len(rules.result()),
        }
        lines = ",\n".join(json.dumps(rule, ensure_ascii=False) for rule in rules.result())
        (target / RULES).write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
    return counts


def load_lines(side: str) -> list[dict[str, str]]:
    return list(read_csv(data_dir() / "reference" / (EU_LINES if side == "EU" else IN_LINES)))


@cache
def load_partners() -> dict[str, tuple[str, str]]:
    """English and Hindi names (Unicode CLDR) of the countries we have trade data for."""
    rows = read_csv(data_dir() / "reference" / "partners.csv")
    return {row["code"]: (row["name"], row["name_hi"]) for row in rows}


@cache
def load_rules() -> tuple[dict[str, Any], ...]:
    return tuple(json.loads((data_dir() / "reference" / RULES).read_text(encoding="utf-8")))


@cache
def load_gsp() -> tuple[GspEntry, ...]:
    """Annex V, followed by the single lines that keep an older and lower rate."""
    folder = data_dir() / "reference"
    annex = [
        GspEntry(r["section"], r["low"], r["high"], r["sensitive"] == "True", r["partial"] == "True")
        for r in read_csv(folder / GSP)
    ]
    older = [
        GspEntry(
            r["section"],
            r["code"],
            r["code"],
            sensitive=True,
            older_share=Decimal(r["share"]),
            older_is_sure=r["is_sure"] == "True",
        )
        for r in read_csv(folder / GSP_OLDER)
    ]
    return (*annex, *older)
