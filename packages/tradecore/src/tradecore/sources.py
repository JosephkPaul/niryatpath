"""Where the official documents live, with checksums so that a changed file is noticed at once."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

_COUNCIL = "https://data.consilium.europa.eu/doc/document/ST-13066-2026-ADD-{n}/en/pdf"
_PUBLICATIONS_OFFICE = "http://publications.europa.eu/resource/celex/{celex}"
EXPECT = "tradecore: checksum of {name} changed. The publisher may have issued a corrigendum; review it, then update"


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    url: str
    sha256: str
    title: str
    accept: str = "application/pdf"


def _treaty(n: int, sha256: str, title: str) -> Source:
    return Source(f"ST-13066-2026-ADD-{n}.pdf", _COUNCIL.format(n=n), sha256, title)


SOURCES: tuple[Source, ...] = (
    _treaty(1, "053746441be5720ea8e27cd1d3e66fd9d28781522c41fe1e832af3ed94e8e695", "India-EU FTA: main text"),
    _treaty(
        2,
        "68f66bc6dc0b1f7ae6218cf81480f9ca84d6a229f0885010f65e291988594694",
        "Annex 2-A notes and EU tariff schedule, part 1",
    ),
    _treaty(
        3, "931965b58b7d48f219cc36a2b1f37c3339b48baed96b0e11a61fb4367c678048", "EU tariff schedule, part 2"
    ),
    _treaty(
        4, "c7080cc16a0c3a679ba5c70e82f532abc80f49a17936ac79737d933f22869e7e", "EU tariff schedule, part 3"
    ),
    _treaty(
        5, "cde2a12eb6c199efbaac53c7c95d3636cb8ad11fde26a45a508e231290d7ff76", "India tariff schedule, part 1"
    ),
    _treaty(
        6,
        "f214deb2f37d7e76e1dad61edb45540b4372be61d421fe720aa39c09134c4418",
        "India tariff schedule, part 2, and steel quotas (Annex 2-B)",
    ),
    _treaty(
        7,
        "df5dbcb18d00fc87500eaed4f6123df32d61cd120a576c508eb107096fb5904b",
        "Annex 3-A to 3-E: rules of origin",
    ),
    Source(
        "32012R0978.html",
        _PUBLICATIONS_OFFICE.format(celex="32012R0978"),
        "146aa13926ac7659312e8e25ad1bddc3b5e7ebe802b2449e8ddd4e0050eb4da6",
        "Regulation (EU) No 978/2012: generalised scheme of tariff preferences",
        "application/xhtml+xml",
    ),
    Source(
        "31998R2820.pdf",
        _PUBLICATIONS_OFFICE.format(celex="31998R2820"),
        "ca0d2362baa23646e33f6c2f0f41bbf832fb97676ff350f7186fa20d2dac45a6",
        "Regulation (EC) No 2820/98: the older GSP rates that still apply to some products",
    ),
    Source(
        "HS2022toHS1996.xlsx",
        "https://unstats.un.org/unsd/classifications/Econ/tables/HS2022toHS1996ConversionAndCorrelationTables.xlsx",
        "4e53fca0670141762b72b31f5650e63236502bed5cf34b966ded4ba3ff33a4ed",
        "United Nations: correlation of product codes between 2022 and 1996",
        "*/*",
    ),
)


class ChecksumError(RuntimeError):
    """The file on the official server is not the one this project was built from."""


def verify(source: Source, content: bytes) -> None:
    actual = hashlib.sha256(content).hexdigest()
    if actual != source.sha256:
        raise ChecksumError(f"{EXPECT.format(name=source.name)} sources.py (now {actual}).")


def fetch_all(folder: Path, fetch: Callable[[str, str], bytes]) -> list[Path]:
    """Download whatever is missing. ``fetch`` receives (url, accept header)."""
    folder.mkdir(parents=True, exist_ok=True)

    def one(source: Source) -> Path:
        target = folder / source.name
        content = target.read_bytes() if target.exists() else fetch(source.url, source.accept)
        verify(source, content)
        if not target.exists():
            target.write_bytes(content)
        return target

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(one, SOURCES))
