"""Ranked export opportunities."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import CatalogueProduct, Opportunity

SortKey = Literal["score", "saving", "market", "india", "growth"]


class OpportunityInfo(BaseModel):
    hs6: str
    name: str
    name_hi: str
    sector: str
    trade_year: int
    score: float
    rank: int
    eu_import_eur: float
    market_growth: float | None
    india_eur: float
    india_share: float
    india_growth: float | None
    india_eur_per_kg: float | None = Field(description="Average price of the imports from India")
    top_rival: str | None
    rival_share: float | None
    normal_pct: float | None
    today_pct: float | None
    agreement_pct: float | None
    agreement_year5_pct: float | None
    yearly_saving_eur: float
    has_other_charges: bool = Field(
        description="A part of the duty depends on weight or recipe. It is missing in the rates."
    )
    has_quota: bool
    parts: dict[str, float] = Field(
        description="Score parts from 0 to 1: duty, size, presence, growth, headroom"
    )


class OpportunityPage(BaseModel):
    items: list[OpportunityInfo]
    total: int


class SectorInfo(BaseModel):
    sector: str
    products: int
    india_eur: float
    yearly_saving_eur: float


def to_info(row: Opportunity, product: CatalogueProduct) -> OpportunityInfo:
    return OpportunityInfo(
        hs6=row.hs6,
        name=product.name,
        name_hi=product.name_hi,
        sector=product.sector,
        trade_year=row.trade_year,
        score=row.score,
        rank=row.overall_rank,
        eu_import_eur=row.eu_import_eur,
        market_growth=row.market_growth,
        india_eur=row.india_eur,
        india_share=row.india_share,
        india_growth=row.india_growth,
        india_eur_per_kg=row.india_eur_per_kg,
        top_rival=row.top_rival,
        rival_share=row.rival_share,
        normal_pct=row.mfn_pct,
        today_pct=row.today_pct,
        agreement_pct=row.fta_year1_pct,
        agreement_year5_pct=row.fta_year5_pct,
        yearly_saving_eur=row.yearly_saving_eur,
        has_other_charges=not row.is_simple,
        has_quota=row.quota_lines > 0,
        parts={
            "duty": row.duty_score,
            "size": row.size_score,
            "presence": row.presence_score,
            "growth": row.growth_score,
            "headroom": row.headroom_score,
        },
    )


_SORT: dict[SortKey, ColumnElement[Any]] = {
    "score": Opportunity.score.desc(),
    "saving": Opportunity.yearly_saving_eur.desc(),
    "market": Opportunity.eu_import_eur.desc(),
    "india": Opportunity.india_eur.desc(),
    "growth": Opportunity.market_growth.desc().nulls_last(),
}


async def ranked(
    session: AsyncSession,
    *,
    sector: str | None = None,
    chapter: str | None = None,
    only_with_saving: bool = False,
    sort: SortKey = "score",
    limit: int = 25,
    offset: int = 0,
) -> OpportunityPage:
    query: Select[Opportunity, CatalogueProduct, int] = select(
        Opportunity,
        CatalogueProduct,
        func.count().over().label("total"),  # total of the filtered rows, without a second query
    ).join(CatalogueProduct, CatalogueProduct.hs6 == Opportunity.hs6)
    if sector:
        query = query.where(CatalogueProduct.sector == sector)
    if chapter:
        query = query.where(Opportunity.chapter == chapter)
    if only_with_saving:
        query = query.where(Opportunity.yearly_saving_eur > 0)
    rows = (
        await session.execute(query.order_by(_SORT[sort], Opportunity.hs6).limit(limit).offset(offset))
    ).all()
    return OpportunityPage(items=[to_info(o, p) for o, p, _ in rows], total=rows[0][2] if rows else 0)


async def sectors(session: AsyncSession) -> list[SectorInfo]:
    query = (
        select(
            CatalogueProduct.sector,
            func.count(),
            func.sum(Opportunity.india_eur),
            func.sum(Opportunity.yearly_saving_eur),
        )
        .join(Opportunity, Opportunity.hs6 == CatalogueProduct.hs6)
        .group_by(CatalogueProduct.sector)
        .order_by(func.sum(Opportunity.yearly_saving_eur).desc())
    )
    return [
        SectorInfo(sector=sector, products=count, india_eur=india or 0, yearly_saving_eur=saving or 0)
        for sector, count, india, saving in (await session.execute(query)).all()
    ]
