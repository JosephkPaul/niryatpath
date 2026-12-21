"""EU import statistics from Eurostat's Comext API (dataset DS-045409, yearly, by HS6 product).

The API has no "all products" query, so requests are split into batches of HS6 codes. Data is free to
reuse with attribution: "Source: Eurostat".
"""

from __future__ import annotations

import csv
import io
import re
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

BASE_URL = "https://ec.europa.eu/eurostat/api/comext/dissemination/sdmx/2.1/data/DS-045409"
WORLD = "EXT_EU27_2020"

#: Main competitors of Indian exporters in the EU, and the duty terms they enjoy there.
PARTNERS: dict[str, str] = {
    "IN": "India",
    "BD": "Bangladesh",
    "CN": "China",
    "PK": "Pakistan",
    "TR": "Türkiye",
    "VN": "Viet Nam",
    WORLD: "All non-EU countries",
}
_INDICATORS = {"VALUE_IN_EUROS": "value_eur", "QUANTITY_IN_100KG": "quantity_100kg"}
Fetch = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class TradeRow:
    hs6: str
    partner: str
    year: int
    value_eur: float
    quantity_100kg: float


def build_url(products: Sequence[str], partners: Iterable[str], since: int) -> str:
    key = f"A.EU27_2020.{'+'.join(partners)}.{'+'.join(products)}.1.{'+'.join(_INDICATORS)}"
    return f"{BASE_URL}/{key}?format=SDMX-CSV&startPeriod={since}"


def parse_sdmx_csv(text: str) -> Iterator[TradeRow]:
    """Pivot the two indicators of each (product, partner, year) onto one row."""
    cells: dict[tuple[str, str, int], dict[str, float]] = defaultdict(dict)
    for row in csv.DictReader(io.StringIO(text)):
        if row["OBS_VALUE"] and re.fullmatch(r"\d{4}", row["TIME_PERIOD"]):
            key = (row["product"], row["partner"], int(row["TIME_PERIOD"]))
            cells[key][_INDICATORS[row["indicators"]]] = float(row["OBS_VALUE"])
    for (hs6, partner, year), values in sorted(cells.items()):
        yield TradeRow(hs6, partner, year, values.get("value_eur", 0.0), values.get("quantity_100kg", 0.0))


def _with_retries(fetch: Fetch, url: str, attempts: int = 4) -> str:
    for attempt in range(1, attempts + 1):
        try:
            return fetch(url)
        except Exception:
            if attempt == attempts:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def download(
    products: Sequence[str], fetch: Fetch, *, since: int, batch_size: int = 80, workers: int = 4
) -> Iterator[TradeRow]:
    """Fetch batches in parallel. Four workers keeps us polite towards a public service."""
    urls = [
        build_url(products[start : start + batch_size], PARTNERS, since)
        for start in range(0, len(products), batch_size)
    ]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for text in pool.map(lambda url: _with_retries(fetch, url), urls):
            yield from parse_sdmx_csv(text)
