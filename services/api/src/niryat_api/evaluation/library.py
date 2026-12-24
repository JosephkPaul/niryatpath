"""Does the search find the right place in the official texts? Asks the questions of ``evals/library.yaml``.

    python -m niryat_api.evaluation.library [--verbose]

Questions marked "test" are counted alone. Nobody may look at them while choosing the numbers of the search.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import statistics
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, TypeAdapter

from niryat_api.evaluation.dataset import Split
from niryat_api.search.knowledge import Found, KnowledgeSearch
from niryat_api.search.library import LawHit
from niryat_api.services import Services
from niryat_api.settings import get_settings


class LibraryQuestion(BaseModel):
    id: str
    question: str
    code: str = ""
    #: Any of these is right: ids of passages without the number behind the last "/".
    places: list[str]
    #: A pattern that the right passage contains.
    says: str = ""
    notes: list[str] = []
    split: Split = "dev"

    def is_answered_by(self, hit: LawHit) -> bool:
        id_ = hit.passage.id
        is_there = any(id_ == place or id_.startswith(f"{place}/") for place in self.places)
        return is_there and bool(re.search(self.says, hit.passage.text))


@dataclass(frozen=True)
class Place:
    question: LibraryQuestion
    found: Found
    seconds: float
    seconds_notes: float

    def has_note(self, first: int) -> bool:
        return any(hit.passage.id in self.question.notes for hit in self.found.notes[:first])

    def has_law(self, first: int) -> bool:
        return any(self.question.is_answered_by(hit) for hit in self.found.laws[:first])


def load(path: Path) -> list[LibraryQuestion]:
    return TypeAdapter(list[LibraryQuestion]).validate_python(yaml.safe_load(path.read_text("utf-8")))


async def ask_all(knowledge: KnowledgeSearch, questions: Sequence[LibraryQuestion]) -> list[Place]:
    places = []
    for question in questions:
        started = time.perf_counter()
        await knowledge.search([question.question], code=question.code, limit=5)
        between = time.perf_counter()
        found = await knowledge.find([question.question], code=question.code)
        places.append(Place(question, found, time.perf_counter() - between, between - started))
    return places


def _share(values: Iterable[bool]) -> float:
    return round(statistics.fmean(values), 2)


def summarise(places: Sequence[Place]) -> dict[str, float]:
    return {
        "questions": len(places),
        "notes alone, first": _share(p.has_note(1) for p in places),
        "notes alone, first 3": _share(p.has_note(3) for p in places),
        "right place in the law, first": _share(p.has_law(1) for p in places),
        "right place in the law, first 2": _share(p.has_law(2) for p in places),
        "right place in the law, first 3": _share(p.has_law(3) for p in places),
        "note or law, first of each": _share(p.has_note(1) or p.has_law(1) for p in places),
        "note or law, first 3 of each": _share(p.has_note(3) or p.has_law(3) for p in places),
        "seconds, notes alone": round(statistics.median(p.seconds_notes for p in places), 3),
        "seconds, both": round(statistics.median(p.seconds for p in places), 3),
        "seconds, both, slowest of 20": round(statistics.quantiles([p.seconds for p in places], n=20)[-1], 3),
    }


async def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, default=Path("evals/library.yaml"))
    parser.add_argument(
        "--verbose", action="store_true", help='show what was found, never for "test" questions'
    )
    options = parser.parse_args()
    services = await Services.start(get_settings())
    try:
        if services.knowledge.library is None:
            raise SystemExit(
                "The official documents are not indexed. Run: python -m niryat_api index-library"
            )
        await services.knowledge.find(["When does the agreement start?"])  # loads the models
        places = await ask_all(services.knowledge, load(options.questions))
    finally:
        await services.close()
    for place in places:
        if options.verbose and place.question.split == "dev":
            marks = "".join(
                "x" if mark else "-" for mark in (place.has_note(1), place.has_law(1), place.has_law(3))
            )
            print(marks, place.question.id, *(_line(hit) for hit in place.found.laws), sep="  ")
    for split in ("dev", "test"):
        print(f"\n{split}")
        for name, value in summarise([p for p in places if p.question.split == split]).items():
            print(f"  {name:<34}{value:>8}")


def _line(hit: LawHit) -> str:
    return f"{hit.passage.id} {hit.relevance or 0:.1f}{' named' if hit.is_named else ''}"


if __name__ == "__main__":
    asyncio.run(_main())
