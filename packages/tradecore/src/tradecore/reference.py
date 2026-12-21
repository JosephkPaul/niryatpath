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
from functools import cache
from pathlib import Path
from typing import Any

from tradecore.duty import parse_duty
from tradecore.gsp import GspEntry, current_rate, parse_annex_v
from tradecore.schedules import ScheduleLine, parse_eu_schedule, parse_india_schedule
from tradecore.staging import describe

EU_LINES = "tariff_lines_eu.csv.gz"
IN_LINES = "tariff_lines_in.csv.gz"
GSP = "gsp_annex_v.csv"
RULES = "origin_rules.json"
TRADE = "eu_imports_hs6.csv.gz"
FX = "fx_rates.csv"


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


def _parse_eu(official: Path) -> list[ScheduleLine]:
    names = (("ST-13066-2026-ADD-2.pdf", 52), ("ST-13066-2026-ADD-3.pdf", 1), ("ST-13066-2026-ADD-4.pdf", 1))
    return list(parse_eu_schedule([(official / name, page) for name, page in names]))


def _parse_india(official: Path) -> list[ScheduleLine]:
    return list(parse_india_schedule([official / f"ST-13066-2026-ADD-{n}.pdf" for n in (5, 6)]))


def _parse_rules(official: Path) -> list[dict[str, Any]]:
    from tradecore.psr import parse_psr

    return [rule.as_dict() for rule in parse_psr(official / "ST-13066-2026-ADD-7.pdf")]


def build(official: Path, target: Path) -> dict[str, int]:
    """Parse the treaty and write the reference files. The three parsers run in parallel processes."""
    with ProcessPoolExecutor(max_workers=3) as pool:
        eu = pool.submit(_parse_eu, official)
        india = pool.submit(_parse_india, official)
        rules = pool.submit(_parse_rules, official)
        gsp = list(parse_annex_v(official / "32012R0978.html"))
        counts = {
            GSP: write_csv(target / GSP, (asdict(entry) for entry in gsp)),
            EU_LINES: write_csv(target / EU_LINES, (enrich(line, gsp) for line in eu.result())),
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
    return tuple(
        GspEntry(r["section"], r["low"], r["high"], r["sensitive"] == "True", r["partial"] == "True")
        for r in read_csv(data_dir() / "reference" / GSP)
    )
