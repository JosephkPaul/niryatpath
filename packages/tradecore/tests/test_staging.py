from datetime import date
from decimal import Decimal

import pytest
from tradecore.duty import parse_duty
from tradecore.staging import Treatment, agreement_year, describe, rate_in_year, timeline, year_bounds

EIF = date(2027, 6, 1)


def rates(base: str, category: str, years: int = 11) -> list[str]:
    return [str(row.duty.ad_valorem) for row in timeline(base, category, EIF, years)]


@pytest.mark.parametrize(
    ("base", "category", "expected"),
    [
        ("12", "A", ["0", "0"]),
        ("12", "B3", ["9.0", "6.0", "3.0", "0"]),
        ("6.5", "B5", ["5.4", "4.3", "3.3", "2.2", "1.1", "0"]),
        ("8", "B7", ["7.0", "6.0", "5.0", "4.0", "3.0", "2.0", "1.0", "0"]),
        ("12", "X", ["12", "12"]),
        ("10", "TR of 30 %", ["7.0", "7.0"]),
    ],
)
def test_eu_categories(base: str, category: str, expected: list[str]) -> None:
    assert rates(base, category, len(expected)) == expected


@pytest.mark.parametrize(
    ("base", "category", "year", "expected"),
    [
        ("11", "E10", 1, "10.0"),
        ("11", "E10", 11, "0"),
        ("150", "AB 10", 1, "75.0"),
        ("150", "AB 10", 11, "40.0"),
        ("150", "AB 7", 8, "40.0"),
        ("55", "TEP 10 (commencing from 6th year)", 5, "55"),
        ("55", "TEP 10 (commencing from 6th year)", 11, "0"),
        ("33", "R10 to 11 %", 1, "31.0"),
        ("33", "R10 to 11 %", 11, "11.0"),
        ("55", "R10 to 10 % (commencing from 6th year)", 5, "55"),
        ("55", "R10 to 10 % (commencing from 6th year)", 6, "47.5"),
        ("55", "R10 to 10 % (commencing from 6th year)", 11, "10.0"),
        ("11", "R0 to 5 %", 1, "5.0"),
    ],
)
def test_india_categories(base: str, category: str, year: int, expected: str) -> None:
    duty, _ = rate_in_year(parse_duty(base), category, year)
    assert str(duty.ad_valorem) == expected


def test_treaty_rounding_example() -> None:
    """Annex 2-A, Section A, paragraph 5: 0.05 rounds up to 0.1, not to even."""
    duty, _ = rate_in_year(parse_duty("0.2"), "B3", 3)
    assert duty.ad_valorem == Decimal("0.1")


def test_agreement_years_follow_the_calendar() -> None:
    assert agreement_year(date(2027, 5, 31), EIF) == 0
    assert agreement_year(EIF, EIF) == 1
    assert agreement_year(date(2028, 1, 1), EIF) == 2
    assert year_bounds(1, EIF) == (EIF, date(2027, 12, 31))
    assert year_bounds(2, EIF) == (date(2028, 1, 1), date(2028, 12, 31))


def test_quota_lines_never_promise_the_in_quota_rate() -> None:
    duty, preferential = rate_in_year(parse_duty("8"), "TRQ-EU Table Grapes", 3)
    assert duty.ad_valorem == 8
    assert not preferential
    assert describe("TRQ-EU Table Grapes").treatment is Treatment.QUOTA


def test_specific_part_is_reduced_too() -> None:
    duty, _ = rate_in_year(parse_duty("8 + 10 EUR/100 kg"), "B3", 2)
    assert str(duty) == "4 % + 5 EUR/100 kg"
