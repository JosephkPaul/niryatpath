"""Reads the official documents again. Needs ``tradecore library fetch``; skipped when they are absent."""

from pathlib import Path

import pytest
from tradecore import reference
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


def test_share_of_duty_free_lines_matches_the_published_figure() -> None:
    """India's government quotes 70.4 % of EU tariff lines free from day one; we count 70.48 %."""
    lines = reference.load_lines("EU")
    share = sum(line["staging"] == "A" for line in lines) / len(lines)
    assert share == pytest.approx(0.704, abs=0.001)
