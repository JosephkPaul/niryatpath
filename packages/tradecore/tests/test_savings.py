from datetime import date
from decimal import Decimal

from tradecore.duty import parse_duty
from tradecore.gsp import GspStatus, current_rate
from tradecore.reference import load_gsp
from tradecore.savings import calculate, is_promising

EIF = date(2027, 6, 1)


def report(code: str, rate: str, category: str, **extra: object):  # type: ignore[no-untyped-def]
    return calculate(
        code=code,
        base_rate=rate,
        category=category,
        value=Decimal(100_000),
        entry_into_force=EIF,
        gsp_entries=load_gsp(),
        **extra,  # type: ignore[arg-type]
    )


def test_t_shirts_are_compared_with_gsp_not_with_the_full_duty() -> None:
    result = report("61091000", "12", "A")
    assert result.baseline == "GSP"
    assert result.today_payable == Decimal("9600.00")
    assert result.years[0].saving == Decimal("9600.00")


def test_exporter_without_gsp_paperwork_saves_the_full_duty() -> None:
    result = report("61091000", "12", "A", uses_gsp=False)
    assert result.baseline == "MFN"
    assert result.years[0].saving == Decimal("12000.00")


def test_gsp_is_suspended_for_indian_car_parts() -> None:
    assert current_rate(load_gsp(), "87089997", parse_duty("3.5")).status is GspStatus.SUSPENDED


def test_gsp_rate_is_kept_while_it_is_lower() -> None:
    """Prepared shrimp, GSP-B5: the staged duty is 10 % in year 3 and 3.3 % in year 5, but GSP already gives 7 %."""
    result = report("16052190", "20", "GSP-B5")
    assert [year.duty_pct for year in result.years[:4]] == [Decimal(7)] * 3 + [Decimal("6.7")]
    assert result.years[5].duty_pct == 0


def test_excluded_product_saves_nothing() -> None:
    result = report("17011410", "33.9 EUR/100 kg", "X", quantities={"kg": Decimal(1000)})
    assert result.total_saving == 0
    assert not is_promising(result)


def test_savings_never_shrink_over_time() -> None:
    for category in ("A", "B3", "B5", "B7", "GSP-B3", "GSP-B5", "GSP-B7", "TR of 30 %"):
        savings = [year.saving for year in report("61091000", "12", category).years]
        assert savings == sorted(savings), category
