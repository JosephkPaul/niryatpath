"""What the EU buyer pays at the door, today and under the agreement."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from functools import cache

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from tradecore.reference import data_dir

from niryat_api.domain.rules_engine import RulesEngine
from niryat_api.domain.tariffs import SavingsRequest, savings_report, shipment_rate
from niryat_api.errors import Unprocessable


class Country(BaseModel):
    code: str
    name: str
    vat_pct: float


class LandedCostRequest(BaseModel):
    code: str = Field(pattern=r"^\d{6,10}$")
    destination: str = Field(pattern=r"^[A-Z]{2}$", examples=["DE"])
    goods_value_eur: Decimal = Field(gt=0, description="FOB value")
    freight_eur: Decimal = Field(default=Decimal(0), ge=0)
    insurance_eur: Decimal = Field(default=Decimal(0), ge=0)
    handling_eur: Decimal = Field(
        default=Decimal(0), ge=0, description="Port, broker and delivery costs in the EU"
    )
    net_weight_kg: Decimal = Field(gt=0)
    units: Decimal = Field(default=Decimal(1), gt=0)
    uses_gsp: bool = True
    agreement_year: int = Field(default=1, ge=1, le=8)
    entry_into_force: date | None = None


class CostBreakdown(BaseModel):
    customs_value: float
    duty: float
    handling: float
    landed_cost: float
    landed_cost_per_unit: float
    import_vat: float
    cash_at_import: float


class LandedCostResponse(BaseModel):
    today: CostBreakdown
    under_agreement: CostBreakdown
    buyer_saves: float
    buyer_saves_per_unit: float
    price_room: float
    price_room_percent: float
    today_duty_text: str
    agreement_duty_text: str
    country: Country


@cache
def countries() -> dict[str, Country]:
    with (data_dir() / "reference" / "eu_vat.csv").open(encoding="utf-8", newline="") as file:
        return {
            row["country_code"]: Country(
                code=row["country_code"], name=row["country"], vat_pct=float(row["standard_vat_pct"])
            )
            for row in csv.DictReader(file)
        }


async def compare(
    session: AsyncSession, engine: RulesEngine, request: LandedCostRequest, default_start: date
) -> LandedCostResponse:
    country = countries().get(request.destination)
    if country is None:
        raise Unprocessable("Choose one of the 27 EU countries.")
    value = request.goods_value_eur + request.freight_eur + request.insurance_eur
    _, report, _ = await savings_report(
        session,
        SavingsRequest(
            code=request.code,
            value_eur=value,
            net_weight_kg=request.net_weight_kg,
            uses_gsp=request.uses_gsp,
            entry_into_force=request.entry_into_force,
        ),
        default_start,
    )
    today = report.gsp.duty if report.baseline == "GSP" else report.mfn
    year = report.years[request.agreement_year - 1]
    agreement_is_better = year.duty_payable < report.today_payable
    await (
        session.commit()
    )  # gives the connection back: a rules engine that has to start first needs some seconds
    result = await engine.landed_cost(
        {
            "goods_value": float(request.goods_value_eur),
            "freight": float(request.freight_eur),
            "insurance": float(request.insurance_eur),
            "handling": float(request.handling_eur),
            "net_weight_kg": float(request.net_weight_kg),
            "units": float(request.units),
            "vat_percent": country.vat_pct,
            "duty_today": shipment_rate(today, report.today_payable, value),
            "duty_under_agreement": shipment_rate(year.duty, year.duty_payable, value)
            if agreement_is_better
            else shipment_rate(today, report.today_payable, value),
        }
    )
    return LandedCostResponse.model_validate(
        {
            **result,
            "today_duty_text": str(today),
            "agreement_duty_text": year.duty_text if agreement_is_better else str(today),
            "country": country,
        }
    )
