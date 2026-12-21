"""Public endpoints: product search, duty, origin rules, EU requirements and markets."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from niryat_api.database.models import CatalogueProduct, WatchEvent
from niryat_api.deps import ServicesDep, SessionDep
from niryat_api.domain import landed_cost, markets, origin, requirements, tariffs
from niryat_api.errors import NotFound

router = APIRouter(tags=["trade"])
HsCode = Annotated[str, Path(pattern=r"^\d{6,10}$", description="6 to 10 digits, without dots")]


class ProductMatch(BaseModel):
    hs6: str
    name: str
    name_hi: str
    sector: str
    is_common: bool


class ProductDetails(ProductMatch):
    duty: tariffs.DutySummary
    lines: list[tariffs.LineInfo]
    market: markets.OpportunityInfo | None
    entry_into_force: date


class News(BaseModel):
    """An official publication that a person has checked."""

    model_config = ConfigDict(from_attributes=True)

    source: str
    url: str
    title: str
    published_on: date | None
    comment: str


class Agreement(BaseModel):
    signed_on: date
    in_force: bool
    start: date  # a forecast until the agreement is in force
    news: list[News]


@router.get("/agreement")
async def agreement(services: ServicesDep, session: SessionDep) -> Agreement:
    """Whether the agreement applies, since or from when, and the latest official news."""
    start = services.settings.entry_into_force
    in_force = services.settings.agreement_in_force and start <= date.today()
    newest = (
        select(WatchEvent)
        .where(WatchEvent.status == "published")
        .order_by(WatchEvent.published_on.desc())
        .limit(5)
    )
    news = [News.model_validate(event) for event in await session.scalars(newest)]
    return Agreement(signed_on=date(2026, 12, 16), in_force=in_force, start=start, news=news)


def _match(product: CatalogueProduct) -> ProductMatch:
    return ProductMatch(
        hs6=product.hs6,
        name=product.name,
        name_hi=product.name_hi,
        sector=product.sector,
        is_common=product.is_common,
    )


@router.get("/products/search")
async def search_products(
    services: ServicesDep,
    q: Annotated[
        str, Query(min_length=2, max_length=200, description="Name in English or Hindi, or an HS code")
    ],
    limit: Annotated[int, Query(ge=1, le=25)] = 8,
) -> list[ProductMatch]:
    return [_match(hit.product) for hit in await services.products.search(q, limit)]


@router.get("/products/{code}")
async def product_details(code: HsCode, services: ServicesDep, session: SessionDep) -> ProductDetails:
    product, lines = await tariffs.product_group(session, code)
    market = await tariffs.opportunity(session, code)
    return ProductDetails(
        **_match(product).model_dump(),
        duty=tariffs.summarise(lines),
        lines=[tariffs.line_info(line) for line in lines],
        market=markets.to_info(market, product) if market else None,
        entry_into_force=services.settings.entry_into_force,
    )


@router.post("/savings")
async def savings(
    body: tariffs.SavingsRequest, services: ServicesDep, session: SessionDep
) -> tariffs.SavingsResponse:
    """Duty today and in each year of the agreement."""
    return await tariffs.calculate_savings(session, body, services.settings.entry_into_force)


@router.get("/countries")
async def countries() -> list[landed_cost.Country]:
    return list(landed_cost.countries().values())


@router.post("/landed-cost")
async def compare_landed_cost(
    body: landed_cost.LandedCostRequest, services: ServicesDep, session: SessionDep
) -> landed_cost.LandedCostResponse:
    """What the buyer pays at the door, today and under the agreement."""
    return await landed_cost.compare(session, services.engine, body, services.settings.entry_into_force)


@router.get("/origin/rules/{code}")
async def origin_rules(code: HsCode, services: ServicesDep) -> origin.OriginRulesResponse:
    if services.products.get(code) is None:
        raise NotFound(f"There is no product group {code[:6]} in the EU tariff.")
    return await origin.origin_rules(services.engine, code)


@router.post("/origin/check")
async def check_origin(body: origin.OriginCheckRequest, services: ServicesDep) -> origin.OriginCheckResponse:
    """Does the product count as Indian under the agreement?"""
    return await origin.check_origin(services.engine, body)


@router.get("/requirements/{code}")
async def eu_requirements(code: HsCode) -> list[requirements.RequirementInfo]:
    """EU rules for the product: safety, chemicals, labels, forests, carbon and paperwork."""
    return requirements.checklist(code, date.today())


@router.get("/opportunities")
async def opportunities(
    session: SessionDep,
    sector: str | None = None,
    only_with_saving: bool = False,
    sort: markets.SortKey = "score",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> markets.OpportunityPage:
    """Product groups ranked by what the agreement changes for Indian exporters."""
    return await markets.ranked(
        session, sector=sector, only_with_saving=only_with_saving, sort=sort, limit=limit, offset=offset
    )


@router.get("/sectors")
async def sectors(session: SessionDep) -> list[markets.SectorInfo]:
    return await markets.sectors(session)
