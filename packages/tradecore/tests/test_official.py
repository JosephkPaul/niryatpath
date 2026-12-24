"""Reads the official documents again. Needs ``tradecore library fetch``; skipped when they are absent."""

from pathlib import Path

import pytest
from tradecore import reference
from tradecore.documents.pdf import read_paragraphs
from tradecore.library import load_documents, path_of, shared_dir
from tradecore.sources import checked_files

SHARED = shared_dir() or Path("shared")
pytestmark = [
    pytest.mark.official,
    pytest.mark.skipif(
        not all(path_of(d, SHARED).is_file() for d in load_documents() if d.id in reference.DOCUMENTS),
        reason="official documents not downloaded",
    ),
]


def test_reference_files_match_the_treaty(tmp_path: Path) -> None:
    counts = reference.build(checked_files(reference.DOCUMENTS, SHARED), tmp_path)
    assert counts[reference.EU_LINES] == 9_728
    assert counts[reference.IN_LINES] == 12_638
    committed = reference.data_dir() / "reference"
    for name in counts:
        fresh, stored = tmp_path / name, committed / name
        if name.endswith(".json"):
            assert fresh.read_text(encoding="utf-8") == stored.read_text(encoding="utf-8")
        else:
            assert list(reference.read_csv(fresh)) == list(reference.read_csv(stored)), name


def test_car_quotas_stand_under_their_price() -> None:
    """Pages 46 to 49 of Annex 2-A. The prices stand over two columns each, and one table goes on after a page break."""
    (document,) = [d for d in load_documents() if d.id == "fta-eu-tariffs-1"]
    rows = [
        p.text.split(" | ") for p in read_paragraphs(path_of(document, SHARED), range(46, 50)) if p.is_row
    ]
    in_quota, again, out_of_quota, assembled, electric = [row for row in rows if row[0] == "Year"]
    assert in_quota == again
    assert [len(row) for row in (in_quota, out_of_quota, assembled, electric)] == [10, 8, 6, 10]
    (year_12, electric_12) = (row for row in rows if row[0] == "12")
    prices = (
        "CIF < 15,000 EUR",
        "15,000 EUR < CIF ≤ 35,000 EUR",
        "35,000 EUR < CIF ≤ 50,000 EUR",
        "CIF > 50,000 EUR",
    )
    quotas = dict(zip(in_quota, year_12, strict=True))
    assert [quotas[f"{price}: Quota Size"] for price in prices] == [
        "No Concession",
        "59,300",
        "57,700",
        "43,000",
    ]
    assert quotas["Total Quota"] == "160,000"
    assert dict(zip(electric, electric_12, strict=True))["CIF ≥ 60,000 EUR: Quota Size"] == "17,500"


def test_share_of_duty_free_lines_matches_the_published_figure() -> None:
    """India's government quotes 70.4 % of EU tariff lines free from day one; we count 70.48 %."""
    lines = reference.load_lines("EU")
    share = sum(line["staging"] == "A" for line in lines) / len(lines)
    assert share == pytest.approx(0.704, abs=0.001)
