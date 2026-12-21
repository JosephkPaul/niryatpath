from decimal import Decimal
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tradecore.duty import Flag, MissingQuantityError, parse_duty

D = Decimal


@pytest.mark.parametrize(
    ("raw", "value", "kg", "expected"),
    [
        ("12", 1000, None, "120.00"),
        ("0", 1000, None, "0.00"),
        ("93.1 EUR/100 kg", 1000, 250, "232.75"),
        ("10.2 + 93.1 EUR/100 kg", 1000, 100, "195.10"),
        ("8 + 5 EUR/100 kg MAX 10", 1000, 1000, "100.00"),
        ("10 MIN 22 EUR/100 kg MAX 56 EUR/100 kg", 1000, 1000, "220.00"),
        ("10 MIN 22 EUR/100 kg MAX 56 EUR/100 kg", 100000, 1000, "560.00"),
        ("172.2 EUR/1,000 kg", 1000, 500, "86.10"),
    ],
)
def test_amount_payable(raw: str, value: int, kg: int | None, expected: str) -> None:
    quantities = {"kg": D(kg)} if kg is not None else None
    assert parse_duty(raw).amount(D(value), quantities) == D(expected)


def test_specific_duty_asks_for_the_quantity_it_needs() -> None:
    duty = parse_duty("93.1 EUR/100 kg")
    assert duty.units_needed == {"kg"}
    with pytest.raises(MissingQuantityError, match="kg"):
        duty.amount(D(100))


def test_unit_written_once_applies_to_the_floor_as_well() -> None:
    duty = parse_duty("11.2 MIN 22 EUR MAX 56 EUR/100 kg")
    assert duty.minimum[0].per == 100
    assert duty.minimum[0].unit == "kg"


def test_agricultural_component_and_entry_price_are_flagged_not_ignored() -> None:
    assert Flag.AGRICULTURAL_COMPONENT in parse_duty("9 + EA MAX 24.2 +ADSZ").flags
    assert Flag.ENTRY_PRICE in parse_duty("Entry Price System").flags
    assert not parse_duty("9 + EA").is_simple


def test_indian_compound_rate_takes_the_higher_amount() -> None:
    duty = parse_duty("20 % or Rs. 255 per piece whichever is higher")
    assert duty.amount(D(1000), {"piece": D(1)}) == D("255.00")
    assert duty.amount(D(2000), {"piece": D(1)}) == D("400.00")


def test_unknown_wording_is_flagged() -> None:
    assert Flag.UNPARSED in parse_duty("seven per cent").flags


def test_rounding_uses_exact_fractions() -> None:
    assert parse_duty("5.7").scaled(Fraction(5, 6), Fraction(5, 6)).ad_valorem == D("4.8")


@given(st.decimals(0, 300, places=1), st.fractions(0, 1, max_denominator=11))
def test_staging_never_raises_the_duty(rate: Decimal, share: Fraction) -> None:
    duty = parse_duty(f"{rate}")
    assert duty.scaled(share, share).ad_valorem <= duty.ad_valorem
