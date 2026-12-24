"""Names that people use for products, next to the official wording of the tariff."""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from functools import cache

from tradecore.reference import data_dir, load_lines, read_csv

_MAX_HEAD = 70


@dataclass(frozen=True, slots=True)
class CommonName:
    name: str
    name_hi: str
    keywords: str


@dataclass(frozen=True, slots=True)
class ProductGroup:
    """An HS6 code with everything needed to find and show it."""

    hs6: str
    chapter: str
    sector: str
    name: str
    name_hi: str
    keywords: str
    is_common: bool
    search_text: str


@cache
def load_common_names() -> dict[str, CommonName]:
    """Curated names in English and Hindi, with Indian trade terms such as "haldi" or "kurta"."""
    path = data_dir() / "knowledge" / "product_names.csv"
    with path.open(encoding="utf-8", newline="") as file:
        return {
            row["hs6"]: CommonName(row["name"], row["name_hi"], row["keywords"])
            for row in csv.DictReader(file)
        }


def _first_clause(text: str) -> str:
    clause = re.split(r";| \(|, whether|, in which|, of a kind", text, maxsplit=1)[0].strip(" ,:")
    if len(clause) <= _MAX_HEAD:
        return clause
    return clause[:_MAX_HEAD].rsplit(" ", 1)[0].rstrip(" ,") + "…"


def title_from_path(path: str) -> str:
    """Shorten "Heading; more words > Of cotton > Other" to "Heading, of cotton"."""
    head, *rest = path.split(" > ")
    title = _first_clause(head)
    detail = next((part for part in reversed(rest) if part.lower() not in ("other", "others")), None)
    if detail is None:
        return f"{title} (other)" if rest else title
    detail = _first_clause(detail)
    if detail.lower() == title.lower():
        return title
    return f"{title}, {detail[0].lower()}{detail[1:]}"


def _shared_path(paths: list[str]) -> str:
    shared: list[str] = []
    for level in zip(*(path.split(" > ") for path in paths), strict=False):
        if len(set(level)) > 1:
            break
        shared.append(level[0])
    return " > ".join(shared) or paths[0].split(" > ")[0]


@cache
def load_products() -> tuple[ProductGroup, ...]:
    """All HS6 product groups of the EU schedule."""
    sectors = {
        row["chapter"]: row["sector"] for row in read_csv(data_dir() / "reference" / "hs_chapters.csv")
    }
    paths: dict[str, list[str]] = defaultdict(list)
    for line in load_lines("EU"):
        paths[line["hs6"]].append(line["full_description"])
    names = load_common_names()
    products = []
    for hs6, descriptions in sorted(paths.items()):
        shared = _shared_path(descriptions)
        common = names.get(hs6)
        words = f"{common.name} {common.name_hi} {common.keywords}" if common else ""
        products.append(
            ProductGroup(
                hs6=hs6,
                chapter=hs6[:2],
                sector=sectors.get(hs6[:2], "Other"),
                name=common.name if common else title_from_path(shared),
                name_hi=common.name_hi if common else "",
                keywords=common.keywords if common else "",
                is_common=common is not None,
                search_text=f"{words} {shared.replace(' > ', '. ')}".strip(),
            )
        )
    return tuple(products)
