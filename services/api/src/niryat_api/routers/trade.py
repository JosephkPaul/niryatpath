"""Public endpoints: product search, duty, origin rules, EU requirements and markets."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel

from niryat_api.assistant.case import Case, CaseFacts, NextQuestion, merge
from niryat_api.assistant.interview import examine_origin, production
from niryat_api.assistant.schemas import ToolResult
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.database.models import CatalogueProduct
from niryat_api.deps import ServicesDep, SessionDep
from niryat_api.domain import landed_cost, markets, origin, requirements, tariffs
from niryat_api.errors import NotFound
from niryat_api.language import Text
from niryat_api.services import Services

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


class Agreement(BaseModel):
    signed_on: date
    in_force: bool
    start: date  # a forecast until the agreement is in force


class OriginGuideRequest(BaseModel):
    case: Case
    facts: CaseFacts = CaseFacts()


class OriginGuide(BaseModel):
    """Where the origin check stands: a question that is still open, or the result."""

    case: Case
    question: NextQuestion | None
    result: ToolResult | None
    production: origin.OriginCheckRequest | None


@router.get("/agreement")
async def agreement(services: ServicesDep) -> Agreement:
    """Whether the agreement applies, and since or from when."""
    start = services.settings.entry_into_force
    in_force = services.settings.agreement_in_force and start <= date.today()
    return Agreement(signed_on=date(2026, 12, 16), in_force=in_force, start=start)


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


def _known_product(services: Services, code: str) -> CatalogueProduct:
    product = services.products.get(code)
    if product is None:
        raise NotFound(f"There is no product group {code[:6]} in the EU tariff.")
    return product


@router.get("/origin/rules/{code}")
async def origin_rules(code: HsCode, services: ServicesDep) -> origin.OriginRulesResponse:
    _known_product(services, code)
    return await origin.origin_rules(services.engine, code)


@router.post("/origin/check")
async def check_origin(body: origin.OriginCheckRequest, services: ServicesDep) -> origin.OriginCheckResponse:
    """Does the product count as Indian under the agreement?"""
    return await origin.check_origin(services.engine, body)


@router.post("/origin/guide")
async def guide_origin(body: OriginGuideRequest, services: ServicesDep) -> OriginGuide:
    """The origin check in questions, as in the conversation: the verdict, or the one question that decides it.

    Nothing is stored. The page sends the case of the last answer back, together with what the user tapped.
    """
    product = _known_product(services, body.case.hs_code)
    case = merge(body.case, body.facts, "tapped")
    if not case.product_name.en:
        case = case.model_copy(update={"product_name": Text(en=product.name, hi=product.name_hi)})
    finding = await examine_origin(services, Toolbox(services), case)
    case = finding.case or case
    return OriginGuide(
        case=case, question=finding.question, result=finding.result, production=production(case)
    )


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
