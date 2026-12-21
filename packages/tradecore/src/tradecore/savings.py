"""Duty saved on a shipment, year by year, compared with what the exporter's buyer pays today."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from tradecore.duty import Duty, parse_duty
from tradecore.gsp import GspEntry, GspRate, GspStatus, current_rate
from tradecore.staging import Staging, Treatment, describe, rate_in_year, year_bounds

ZERO = Decimal(0)
#: GSP-B3, -B5 and -B7 lines keep a lower GSP rate until the end of year 7 (Annex 2-A, Section C).
GSP_STANDSTILL_YEARS = 7


@dataclass(frozen=True, slots=True)
class YearSaving:
    year: int
    starts: date
    ends: date
    duty: Duty
    duty_payable: Decimal
    saving: Decimal
    preferential: bool

    @property
    def duty_text(self) -> str:
        return str(self.duty)

    @property
    def duty_pct(self) -> Decimal | None:
        """The percentage, or None when weight or a floor also matters."""
        return self.duty.ad_valorem if self.duty.is_simple else None


@dataclass(frozen=True, slots=True)
class SavingsReport:
    code: str
    staging: Staging
    mfn: Duty
    mfn_payable: Decimal
    gsp: GspRate
    today_payable: Decimal
    baseline: str
    years: tuple[YearSaving, ...]

    @property
    def total_saving(self) -> Decimal:
        return sum((y.saving for y in self.years), ZERO)


def _preferential_duty(base: Duty, category: str, year: int, gsp: GspRate) -> tuple[Duty, bool]:
    duty, preferential = rate_in_year(base, category, year)
    gsp_usable = gsp.status in (GspStatus.REDUCED, GspStatus.DUTY_FREE)
    if category == "TR GSP" and gsp_usable:
        return gsp.duty, True
    if category.startswith("GSP-") and year <= GSP_STANDSTILL_YEARS and gsp_usable and gsp.duty.is_simple:
        return min((duty, gsp.duty), key=lambda d: d.ad_valorem), True
    return duty, preferential


def calculate(
    *,
    code: str,
    base_rate: str,
    category: str,
    value: Decimal,
    entry_into_force: date,
    gsp_entries: Sequence[GspEntry] = (),
    uses_gsp: bool = True,
    quantities: dict[str, Decimal] | None = None,
    years: int = 8,
) -> SavingsReport:
    """Compare today's duty with each agreement year.

    ``value`` is the customs value (CIF, in euro). ``uses_gsp`` is False when the buyer does not claim GSP
    today, for example because no REX statement is supplied.
    """
    mfn = parse_duty(base_rate)
    gsp = current_rate(gsp_entries, code, mfn)
    mfn_payable = mfn.amount(value, quantities)
    claims_gsp = uses_gsp and gsp.status in (GspStatus.REDUCED, GspStatus.DUTY_FREE)
    today = min(mfn_payable, gsp.duty.amount(value, quantities)) if claims_gsp else mfn_payable
    rows: list[YearSaving] = []
    for year in range(1, years + 1):
        starts, ends = year_bounds(year, entry_into_force)
        duty, preferential = _preferential_duty(mfn, category, year, gsp)
        payable = min(duty.amount(value, quantities), today)
        rows.append(
            YearSaving(
                year=year,
                starts=starts,
                ends=ends,
                duty=duty,
                duty_payable=payable,
                saving=today - payable,
                preferential=preferential,
            )
        )
    return SavingsReport(
        code=code,
        staging=describe(category),
        mfn=mfn,
        mfn_payable=mfn_payable,
        gsp=gsp,
        today_payable=today,
        baseline="GSP" if claims_gsp and today < mfn_payable else "MFN",
        years=tuple(rows),
    )


def is_promising(report: SavingsReport) -> bool:
    """True when the agreement changes something for this product."""
    return report.staging.treatment is not Treatment.EXCLUDED and report.total_saving > 0
