"""Writes the files that arrive in the landing volume.

Tariffs, trade, chapters and the official texts are real. The events of the application are invented here, with the
problems that real events have: duplicates, late ratings, broken rows and a new column. For real events use
``niryat export-events``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import re
import shutil
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from tradecore.knowledge import load_passages
from tradecore.library import Document, DocumentPassage, copy_of
from tradecore.reference import data_dir, read_csv, write_csv

STATES = (
    "Tamil Nadu",
    "Gujarat",
    "Maharashtra",
    "Kerala",
    "Uttar Pradesh",
    "Punjab",
    "West Bengal",
    "Karnataka",
)
OUTCOMES = ("answered",) * 85 + ("clarify",) * 6 + ("refused",) * 4 + ("fallback",) * 5


def _version(rows: list[dict[str, Any]]) -> str:
    """Auto Loader reads each file name only once, so the name of a file that we edit comes from its content."""
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def write_reference(target: Path) -> int:
    """Real data: tariff lines, chapters, and imports with one file per year, as a new year would arrive."""
    reference = data_dir() / "reference"
    files = 0
    for side in ("eu", "in"):
        folder = target / "tariff_lines" / f"side_{side}"
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(reference / f"tariff_lines_{side}.csv.gz", folder / "2026-12-16.csv.gz")
        files += 1
    (target / "chapters").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(reference / "hs_chapters.csv", target / "chapters" / "hs_chapters.csv")
    names = data_dir() / "knowledge" / "product_names.csv"
    version = hashlib.sha256(names.read_text(encoding="utf-8").encode()).hexdigest()  # equal on every system
    shutil.rmtree(target / "product_names", ignore_errors=True)
    (target / "product_names").mkdir(parents=True)
    shutil.copyfile(names, target / "product_names" / f"product_names-{version[:12]}.csv")
    fields = {"id", "note_id", "title", "heading", "text", "topics", "hs", "confidence"}
    notes = [p.model_dump(mode="json", include=fields) for p in load_passages()]
    shutil.rmtree(target / "notes", ignore_errors=True)
    _json_lines(target / "notes" / f"notes-{_version(notes)[:12]}.json.gz", notes)
    years: dict[str, list[dict[str, str]]] = {}
    for row in read_csv(reference / "eu_imports_hs6.csv.gz"):
        years.setdefault(row["year"], []).append(row)
    for year, rows in years.items():
        folder = target / "imports" / f"year_{year}"
        folder.mkdir(parents=True, exist_ok=True)
        write_csv(folder / "published.csv.gz", rows)
        files += 1
    return files + 3


def write_library(target: Path, documents: Iterable[Document], passages: Iterable[DocumentPassage]) -> int:
    """The official texts, and the list that says what must arrive. Returns the number of documents.

    Every version of a file gets a name of its own, because Auto Loader reads each name only once. The name comes from the
    text, so a document that did not change is not read, and not embedded, again.
    """
    by_document: dict[str, list[DocumentPassage]] = {}
    for passage in passages:
        by_document.setdefault(passage.document_id, []).append(passage)
    for old in ("documents", "passages"):  # versions that an earlier call has written
        shutil.rmtree(target / old, ignore_errors=True)
    listed = []
    for document in documents:
        own = by_document.get(document.id)
        if not own or not document.is_searched:
            continue
        rows = [
            {
                **passage.model_dump(mode="json"),
                "short_title": document.short_title,
                "link": document.link(passage.page, passage.anchor),
            }
            for passage in own
        ]
        version = _version(rows)
        _json_lines(
            target / "passages" / f"{document.id}-{version[:12]}.json.gz",
            ({**row, "made_from": version} for row in rows),
        )
        fields = {"id", "title", "short_title", "publisher", "version", "licence", "note"}
        listed.append(
            {
                **document.model_dump(include=fields),
                "link": document.link(),
                "made_from": version,
                "places": sorted({re.sub(r", page \d+$", "", p.place) for p in own}),
                "passages": len(own),
            }
        )
    if listed:
        _json_lines(target / "documents" / f"{_version(listed)[:12]}.json.gz", listed)
    else:  # the folders must exist, or the pipeline cannot read them
        for name in ("documents", "passages"):
            (target / name).mkdir(parents=True, exist_ok=True)
            (target / name / "nothing.json").touch()
    return len(listed)


#: Genie skips longer files.
MOST_PAGES = 500


def copy_documents(target: Path, documents: Iterable[Document], shared: Path) -> tuple[list[str], list[str]]:
    """The official PDF files under names that a person understands: (copied, too long).

    Laws of the EU and web pages are HTML files, which Genie does not read. Their text is in the passages.
    """
    import pypdfium2

    copied, too_long = [], []
    target.mkdir(parents=True, exist_ok=True)
    for document in documents:
        path = copy_of(document, shared)
        if path is None or path.suffix != ".pdf" or not document.is_searched:
            continue
        name = f"{document.short_title}, {document.title.partition(': ')[2] or document.title}.pdf"
        with pypdfium2.PdfDocument(path) as pdf:
            pages = len(pdf)
        if pages > MOST_PAGES:
            too_long.append(f"{name} ({pages} pages)")
        else:
            shutil.copyfile(path, target / name)
            copied.append(name)
    return copied, too_long


def _json_lines(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as file:
        for row in rows:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_invented_events(target: Path, days: int = 14, exporters: int = 60, seed: int = 7) -> dict[str, int]:
    """The same seed always gives the same files, so a test can count on them."""
    chance = random.Random(seed)
    products = [row["hs6"] for row in read_csv(data_dir() / "marts" / "opportunity.csv.gz")]
    sectors = sorted({row["sector"] for row in read_csv(data_dir() / "reference" / "hs_chapters.csv")})
    first = date(2026, 12, 1)
    people = [
        {
            "user_ref": hashlib.sha256(f"{seed}-{n}".encode()).hexdigest()[:16],
            "state": chance.choice(STATES),
            "sector": chance.choice(sectors),
            "locale": chance.choices(["en", "hi"], [7, 3])[0],
            "is_active": "true",
        }
        for n in range(exporters)
    ]
    counts = {"events": 0, "duplicates": 0, "broken": 0, "late_ratings": 0, "moves": 0}
    waiting: list[dict[str, Any]] = []
    for number in range(days):
        day = first + timedelta(days=number)
        if number:
            chance.choice(people)["state"] = chance.choice(STATES)
            counts["moves"] += 1
        _json_lines(target / "exporters" / f"{day}.json.gz", [{**p, "taken_on": str(day)} for p in people])
        exported = datetime(day.year, day.month, day.day, 23, 30, tzinfo=UTC)
        events = []
        for old in waiting:  # yesterday's answers that got a rating today
            events.append(
                {**old, "rating": chance.choice(["1", "1", "1", "-1"]), "exported_at": exported.isoformat()}
            )
            counts["late_ratings"] += 1
        waiting = []
        for n in range(chance.randint(40, 90)):
            tokens = chance.randint(900, 4200)
            event = {
                "event_id": hashlib.sha256(f"{seed}-{day}-{n}".encode()).hexdigest()[:32],
                "event_time": (exported - timedelta(minutes=chance.randint(1, 1300))).isoformat(),
                "user_ref": chance.choice(people)["user_ref"],
                "product_code": chance.choice(products[:400]) if chance.random() < 0.8 else "",
                "topics": json.dumps(
                    chance.sample(["duty", "origin", "requirements", "market"], chance.randint(1, 2))
                ),
                "outcome": chance.choice(OUTCOMES),
                "language": chance.choices(["en", "hi"], [7, 3])[0],
                "rating": "",
                "model": "claude-haiku-5-5",
                "input_tokens": str(tokens),
                "output_tokens": str(tokens // 6),
                "cost_usd": f"{tokens * 1e-7 + tokens / 6 * 5e-7:.7f}",
                "exported_at": exported.isoformat(),
            }
            if number >= days // 2:
                event["channel"] = chance.choice(
                    ["web", "mcp"]
                )  # a new version of the app sends one more field
            events.append(event)
            counts["events"] += 1
            if chance.random() < 0.1:
                waiting.append(event)
            if chance.random() < 0.03:
                events.append(dict(event))
                counts["duplicates"] += 1
            if chance.random() < 0.02:
                events.append({**event, "event_id": f"broken-{day}-{n}", "cost_usd": "-1"})
                counts["broken"] += 1
        _json_lines(target / "answers" / f"{day}.json.gz", events)
    return counts
