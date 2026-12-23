"""Drafts the Statement on Origin of Annex 3-C."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import Business, Statement
from niryat_api.errors import Unprocessable

DECLARATION = (
    "The exporter of the products covered by this document declares that these products are of India origin."
)
QUOTA_PHRASE = (
    "Product originating in accordance with the PSR specified in Appendix 3-B-4 (Origin quotas and alternatives to the"
    " product-specific rules of origin in Annex 3-B)"
)


class StatementRequest(BaseModel):
    """What the exporter has to provide. The rest comes from the business profile."""

    product_description: str = Field(min_length=3, max_length=500)
    hs_code: str = Field(
        pattern=r"^\d{2,6}$", description="At the level of the product rule: 2, 4 or 6 digits"
    )
    criterion: Literal["WO", "PSR"]
    invoice_number: str = Field(min_length=1, max_length=60)
    invoice_date: date
    importer_name: str = Field(default="", max_length=200)
    importer_address: str = Field(default="", max_length=400)
    uses_eu_materials: bool = Field(default=False, description='Box 8: "Y" if Article 3.2(3) was applied')
    uses_origin_quota: bool = False
    place: str = Field(min_length=2, max_length=100)
    statement_date: date
    product_id: uuid.UUID | None = None


class StatementContent(BaseModel):
    """The ten boxes of the template."""

    number: str
    exporter_name: str
    exporter_reference: str
    exporter_address: str
    importer_name: str
    importer_address: str
    document: str
    product_description: str
    hs_code: str
    origin_criterion: str
    article_3_2_3: Literal["Y", "N"]
    declaration: str
    place_and_date: str
    valid_until: date
    is_usable: bool
    warnings: list[str]


class StatementInfo(BaseModel):
    id: uuid.UUID
    content: StatementContent


def _box_seven(request: StatementRequest) -> str:
    return f"{request.criterion}. {QUOTA_PHRASE}" if request.uses_origin_quota else request.criterion


def _warnings(business: Business, start: date, request: StatementRequest) -> list[str]:
    warnings = []
    if request.statement_date < start:
        warnings.append(
            f"The agreement is not in force yet. We expect it from {start:%d %B %Y}. Use this draft to prepare, not to claim"
            " the lower duty."
        )
    if not business.iec:
        warnings.append("Add your IEC to the business profile. It is the exporter reference in box 2.")
    warnings.append(
        "India may require you to generate or upload the statement in its electronic system (Article 3.16)."
    )
    return warnings


async def _next_number(session: AsyncSession, business: Business, year: int) -> str:
    prefix = f"{business.iec or 'DRAFT'}-{year}-"
    count = await session.scalar(
        select(func.count())
        .select_from(Statement)
        .where(Statement.business_id == business.id, Statement.number.startswith(prefix))
    )
    return f"{prefix}{(count or 0) + 1:05d}"


async def draft_content(
    session: AsyncSession, business: Business, request: StatementRequest, start: date
) -> StatementContent:
    """Everything except saving. The assistant shows this to the user before it asks for approval."""
    if len(request.hs_code) not in (2, 4, 6):
        raise Unprocessable("The HS code on the statement has 2, 4 or 6 digits, like the rule you use.")
    if not business.name:
        raise Unprocessable("Add the name of your company to your profile first. The statement needs an exporter.")
    return StatementContent(
        number=await _next_number(session, business, request.statement_date.year),
        exporter_name=business.name,
        exporter_reference=business.iec,
        exporter_address=business.address,
        importer_name=request.importer_name,
        importer_address=request.importer_address,
        document=f"Invoice {request.invoice_number} of {request.invoice_date:%d %B %Y}",
        product_description=request.product_description,
        hs_code=request.hs_code,
        origin_criterion=_box_seven(request),
        article_3_2_3="Y" if request.uses_eu_materials else "N",
        declaration=DECLARATION,
        place_and_date=f"{request.place}, {request.statement_date:%d %B %Y}",
        valid_until=request.statement_date + timedelta(days=365),
        is_usable=request.statement_date >= start and bool(business.iec),
        warnings=_warnings(business, start, request),
    )


async def save_statement(
    session: AsyncSession,
    business: Business,
    request: StatementRequest,
    start: date,
    exporter: Business | None = None,
) -> StatementInfo:
    """``exporter`` is the business as the user approved it on the draft, if that differs from the profile."""
    content = await draft_content(session, exporter or business, request, start)
    row = Statement(
        business_id=business.id,
        product_id=request.product_id,
        number=content.number,
        content=content.model_dump(mode="json"),
    )
    session.add(row)
    await session.flush()
    return StatementInfo(id=row.id, content=content)
