"""Product details and duty savings."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tradecore.duty import Duty, MissingQuantityError, parse_duty
from tradecore.hs import digits
from tradecore.reference import load_gsp
from tradecore.savings import SavingsReport, calculate
from tradecore.staging import describe

from niryat_api.database.models import CatalogueProduct, Opportunity, TariffLine
from niryat_api.errors import NotFound, Unprocessable


class Text(BaseModel):
    """The same sentence in both languages of the app."""

    en: str
    hi: str


#: The lists go by CAS number, so an HS code alone cannot tell whether a substance is on them.
MEDICINE_NOTE = Text(
    en="Many medicine ingredients are already duty-free for every country (EU list of INN substances). If yours is on"
    " that list, there is no saving. Look up the CAS number in TARIC.",
    hi="दवाओं के कई रसायन हर देश के लिए पहले से शुल्क-मुक्त हैं (EU की INN सूची)। अगर आपका रसायन उस सूची में है, तो कोई बचत नहीं है।"
    " TARIC में CAS नंबर से जाँचें।",
)


class StagingInfo(BaseModel):
    code: str
    label: str
    label_hi: str
    treatment: str
    free_from_year: int | None


class LineInfo(BaseModel):
    """One 8-digit line of the EU tariff."""

    code: str
    description: str
    base_rate: str
    mfn_pct: float | None
    gsp_status: str | None
    gsp_pct: float | None
    staging: StagingInfo
    source: str


class DutySummary(BaseModel):
    """The spread over the 8-digit lines of a product group."""

    normal_min_pct: float | None
    normal_max_pct: float | None
    has_other_charges: bool = Field(
        description="Some lines also charge an amount per kilogram or have a quota"
    )
    free_on_day_one: int
    lines: int
    treatment: Literal["duty_free", "phased", "reduced", "quota", "excluded", "gsp_level", "mixed"]


class YearRow(BaseModel):
    year: int
    starts: date
    ends: date
    duty_text: str
    duty_pct: float | None
    duty_payable: float
    saving: float


class SavingsRequest(BaseModel):
    code: str = Field(pattern=r"^\d{4}[\d ]{2,8}$", examples=["61091000"])
    value_eur: Decimal = Field(
        gt=0, le=1_000_000_000, description="Customs value: goods, freight and insurance"
    )
    net_weight_kg: Decimal | None = Field(default=None, gt=0)
    uses_gsp: bool = Field(default=True, description="Does the buyer claim the lower GSP duty today?")
    entry_into_force: date | None = None


class SavingsResponse(BaseModel):
    code: str
    description: str
    value_eur: float
    normal_duty_text: str
    normal_duty_eur: float
    gsp_status: str
    gsp_duty_text: str
    today_basis: Literal["GSP", "MFN"]
    today_eur: float
    staging: StagingInfo
    entry_into_force: date
    years: list[YearRow]
    first_year_saving_eur: float
    total_saving_eur: float
    notes: list[Text]


def staging_info(category: str) -> StagingInfo:
    staging = describe(category)
    return StagingInfo(
        code=category,
        label=staging.explanation,
        label_hi=staging.explanation_hi,
        treatment=staging.treatment.value,
        free_from_year=staging.free_from_year,
    )


def line_info(line: TariffLine) -> LineInfo:
    return LineInfo(
        code=line.code,
        description=line.full_description,
        base_rate=line.base_rate,
        mfn_pct=line.mfn_pct,
        gsp_status=line.gsp_status,
        gsp_pct=line.gsp_pct,
        staging=staging_info(line.staging),
        source=f"FTA Annex 2-A, {line.source_doc}, page {line.source_page}",
    )


def summarise(lines: Sequence[TariffLine]) -> DutySummary:
    rates = [line.mfn_pct for line in lines if line.mfn_pct is not None]
    treatments = {line.treatment for line in lines}
    return DutySummary(
        normal_min_pct=min(rates, default=None),
        normal_max_pct=max(rates, default=None),
        has_other_charges=any("EUR" in line.base_rate or "MAX" in line.base_rate for line in lines),
        free_on_day_one=sum(line.treatment == "duty_free" for line in lines),
        lines=len(lines),
        treatment=treatments.pop() if len(treatments) == 1 else "mixed",  # type: ignore[arg-type]
    )


def duty_text(line: TariffLine) -> str:
    """Today's duty of one line, for example "12 %, or 4.2 % with GSP"."""
    normal = str(parse_duty(line.base_rate))
    has_gsp = line.gsp_status in ("reduced", "duty_free") and line.gsp_pct is not None
    return f"{normal}, or {line.gsp_pct:g} % with GSP" if has_gsp and line.gsp_pct != line.mfn_pct else normal


def group_by_duty(lines: Sequence[TariffLine]) -> list[tuple[list[str], str, StagingInfo]]:
    """Lines that pay the same today and later: their codes, today's duty and the plan of the agreement."""
    groups: dict[tuple[str, str], list[str]] = {}
    for line in lines:
        groups.setdefault((duty_text(line), line.staging), []).append(line.code)
    return [(codes, duty, staging_info(staging)) for (duty, staging), codes in groups.items()]


async def eu_lines(session: AsyncSession, code: str) -> list[TariffLine]:
    """Lines of a product group, or the single line if the code has 8 digits."""
    wanted = digits(code)
    query = select(TariffLine).where(TariffLine.side == "EU").order_by(TariffLine.code)
    query = query.where(TariffLine.code == wanted if len(wanted) >= 8 else TariffLine.hs6 == wanted[:6])
    return list(await session.scalars(query))


async def product_group(session: AsyncSession, code: str) -> tuple[CatalogueProduct, list[TariffLine]]:
    hs6 = digits(code)[:6]
    product = await session.get(CatalogueProduct, hs6)
    if product is None:
        raise NotFound(f"There is no EU tariff group {hs6}. Search for the product by name instead.")
    return product, await eu_lines(session, hs6)


async def opportunity(session: AsyncSession, code: str) -> Opportunity | None:
    return await session.get(Opportunity, digits(code)[:6])


def _notes(report: SavingsReport, line: TariffLine, uses_gsp: bool) -> list[Text]:
    notes = []
    if report.gsp.status.value in ("reduced", "duty_free") and uses_gsp and report.mfn_payable > 0:
        source = "We calculated the rate from Regulation (EU) No 978/2012, so check it in TARIC before you quote a price."
        source_hi = "हमने यह दर विनियम (EU) 978/2012 से निकाली है। कीमत बताने से पहले TARIC में जाँचें।"
        notes.append(Text(en=f"{report.gsp.note} {source}", hi=f"{report.gsp.note_hi} {source_hi}"))
    if report.gsp.status.value == "suspended":
        notes.append(
            Text(
                en="GSP is suspended for this product group from India until the end of 2028.",
                hi="भारत के इस उत्पाद समूह के लिए GSP 2028 के अंत तक निलंबित है।",
            )
        )
    if line.treatment == "quota":
        notes.append(
            Text(
                en="The lower rate only applies inside a yearly quota. Ask your buyer whether quota is still available.",
                hi="कम दर केवल सालाना कोटे के भीतर मिलती है। अपने खरीदार से पूछें कि कोटा बचा है या नहीं।",
            )
        )
    if line.treatment == "excluded":
        notes.append(
            Text(
                en="This product is excluded from the agreement, so the duty does not change.",
                hi="यह उत्पाद समझौते में शामिल नहीं है, इसलिए शुल्क नहीं बदलता।",
            )
        )
    if line.code.startswith("29") and report.mfn_payable > 0:
        notes.append(MEDICINE_NOTE)
    if report.mfn.flags:
        notes.append(
            Text(
                en="This duty also has a part that depends on the recipe or the entry price. We cannot calculate that part.",
                hi="इस शुल्क का एक हिस्सा सामग्री या प्रवेश मूल्य पर निर्भर है। हम उस हिस्से की गणना नहीं कर सकते।",
            )
        )
    return notes


async def calculate_savings(
    session: AsyncSession, request: SavingsRequest, default_start: date
) -> SavingsResponse:
    line, report, start = await savings_report(session, request, default_start)
    return SavingsResponse(
        code=line.code,
        description=line.full_description,
        value_eur=float(request.value_eur),
        normal_duty_text=str(report.mfn),
        normal_duty_eur=float(report.mfn_payable),
        gsp_status=report.gsp.status.value,
        gsp_duty_text=str(report.gsp.duty),
        today_basis="GSP" if report.baseline == "GSP" else "MFN",
        today_eur=float(report.today_payable),
        staging=staging_info(line.staging),
        entry_into_force=start,
        years=[
            YearRow(
                year=y.year,
                starts=y.starts,
                ends=y.ends,
                duty_text=y.duty_text,
                duty_pct=float(y.duty_pct) if y.duty_pct is not None else None,
                duty_payable=float(y.duty_payable),
                saving=float(y.saving),
            )
            for y in report.years
        ],
        first_year_saving_eur=float(report.years[0].saving),
        total_saving_eur=float(report.total_saving),
        notes=_notes(report, line, request.uses_gsp),
    )


async def savings_report(
    session: AsyncSession, request: SavingsRequest, default_start: date
) -> tuple[TariffLine, SavingsReport, date]:
    code = digits(request.code)
    lines = await eu_lines(session, code)
    if not lines:
        raise NotFound(f"There is no EU tariff line {code}.")
    if len(lines) > 1 and len({(line.base_rate, line.staging, line.gsp_pct) for line in lines}) > 1:
        raise Unprocessable(
            "This product group has several duty rates. Choose the exact 8-digit code.",
            choices=[line.code for line in lines],
        )
    line = lines[0]
    start = request.entry_into_force or default_start
    quantities = {}
    if request.net_weight_kg is not None:
        quantities = {"kg": request.net_weight_kg}
    try:
        report = calculate(
            code=line.code,
            base_rate=line.base_rate,
            category=line.staging,
            value=request.value_eur,
            entry_into_force=start,
            gsp_entries=load_gsp(),
            uses_gsp=request.uses_gsp,
            quantities=quantities,
        )
    except MissingQuantityError as error:
        if error.unit == "kg":
            raise Unprocessable(
                "This duty is charged by weight. Enter the net weight in kilograms."
            ) from error
        raise Unprocessable(
            f"This duty is charged per {error.unit}, which we do not calculate yet. See the duty text: {line.base_rate}"
        ) from error
    return line, report, start


def shipment_rate(duty: Duty, payable: Decimal, value: Decimal) -> dict[str, float]:
    """The duty in the form the cost calculator accepts.

    A percentage and an amount per 100 kg pass through. Anything more complex (floors, ceilings, other units)
    becomes the percentage that this shipment really pays.
    """
    weight_terms = [t for t in duty.terms if not t.is_ad_valorem]
    plain = not duty.flags and not duty.minimum and not duty.maximum
    if plain and all(t.unit == "kg" for t in weight_terms):
        per_100_kg = sum((t.rate * 100 / t.per for t in weight_terms), Decimal(0))
        return {"percent": float(duty.ad_valorem), "per_hundred_kg": float(per_100_kg)}
    return {"percent": float(payable * 100 / value), "per_hundred_kg": 0.0}
