from datetime import date

import pytest
from tradecore.compliance import Severity, load_requirements, requirements_for
from tradecore.hs import in_range
from tradecore.knowledge import load_notes, load_passages, parse_note


def test_passages_are_unique_and_a_sensible_size() -> None:
    passages = load_passages()
    assert len({p.id for p in passages}) == len(passages) > 90
    longest = max(passages, key=lambda p: len(p.text))
    assert len(longest.text) < 1200, longest.id  # fits a 512-token embedding window


def test_every_note_names_its_sources() -> None:
    for note in load_notes():
        assert note.sources, note.id
        assert all(s.url.startswith("https://") for s in note.sources), note.id
        assert note.verified_on >= date(2026, 12, 1)


def test_note_without_front_matter_is_rejected() -> None:
    with pytest.raises(ValueError, match="front matter"):
        parse_note("## Question\nAnswer")


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("610910", {"textile-fibre-label", "consumer-product-safety", "reach-restrictions"}),
        ("030617", {"animal-products", "food-safety", "catch-certificate"}),
        ("940360", {"deforestation", "consumer-product-safety"}),
        ("760410", {"cbam"}),
        ("841370", {"ce-machinery"}),
        ("090411", {"food-safety", "increased-controls"}),
    ],
)
def test_products_get_the_right_rules(code: str, expected: set[str]) -> None:
    assert expected <= {r.id for r in requirements_for(code)}


def test_clothing_is_not_asked_for_carbon_data() -> None:
    assert "cbam" not in {r.id for r in requirements_for("610910")}


def test_blockers_come_first() -> None:
    severities = [r.severity for r in requirements_for("610910")]
    assert severities[0] is Severity.BLOCKER
    assert severities == sorted(severities, key=[Severity.BLOCKER, Severity.IMPORTANT, Severity.ADVICE].index)


def test_requirement_ids_are_unique() -> None:
    ids = [r.id for r in load_requirements()]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(
    ("spec", "code", "expected"),
    [("61-63", "620342", True), ("61-63", "640399", False), ("8517", "851712", True), ("*", "010121", True)],
)
def test_hs_ranges(spec: str, code: str, expected: bool) -> None:
    assert in_range(code, spec) is expected
