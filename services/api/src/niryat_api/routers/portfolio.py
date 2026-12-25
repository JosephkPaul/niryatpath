"""The user's own products and documents."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import Business, Product, Statement
from niryat_api.deps import BusinessDep, ServicesDep, SessionDep, UserDep
from niryat_api.domain import origin, statements
from niryat_api.errors import NotFound, Unprocessable

router = APIRouter(prefix="/my", tags=["my business"])


#: The database keeps four decimal places. Something smaller would be saved as 0, and a price of 0 could never be read again.
Amount = Annotated[Decimal, Field(ge=Decimal("0.0001"))]


class ProductForm(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    code: str = Field(pattern=r"^\d{6,10}$")
    destination: str = Field(default="DE", pattern=r"^[A-Z]{2}$")
    ex_works_price: Amount | None = None
    fob_price: Amount | None = None
    net_weight_kg: Amount | None = None
    rule_id: str | None = Field(default=None, max_length=200)
    operations: list[str] = Field(default_factory=list, max_length=60)
    materials: list[origin.MaterialInput] = Field(default_factory=list, max_length=200)


class SavedProduct(ProductForm):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    last_verdict: origin.Verdict | None
    updated_at: datetime


class CheckedProduct(BaseModel):
    product: SavedProduct
    result: origin.OriginCheckResponse


async def _own_product(session: AsyncSession, business: Business, product_id: uuid.UUID) -> Product:
    product = await session.get(Product, product_id)
    if product is None or product.business_id != business.id:
        raise NotFound(
            "This product does not exist in your account."
        )  # the same answer for other people's products
    return product


def _apply(product: Product, form: ProductForm) -> None:
    for field, value in form.model_dump(exclude={"materials"}).items():
        setattr(product, field, value)
    product.materials = [material.model_dump(mode="json") for material in form.materials]


@router.get("/products")
async def list_products(user: UserDep, session: SessionDep) -> list[SavedProduct]:
    """Empty also for a person who has no company yet."""
    rows = await session.scalars(
        select(Product).join(Business).where(Business.owner_id == user.id).order_by(Product.updated_at.desc())
    )
    return [SavedProduct.model_validate(row) for row in rows]


@router.post("/products", status_code=201)
async def add_product(
    form: ProductForm, business: BusinessDep, services: ServicesDep, session: SessionDep
) -> SavedProduct:
    if services.products.get(form.code) is None:
        raise Unprocessable(f"There is no product group {form.code[:6]} in the EU tariff.")
    product = Product(business_id=business.id)
    _apply(product, form)
    session.add(product)
    await session.flush()
    return SavedProduct.model_validate(product)


@router.get("/products/{product_id}")
async def get_product(product_id: uuid.UUID, business: BusinessDep, session: SessionDep) -> SavedProduct:
    return SavedProduct.model_validate(await _own_product(session, business, product_id))


@router.put("/products/{product_id}")
async def update_product(
    product_id: uuid.UUID, form: ProductForm, business: BusinessDep, session: SessionDep
) -> SavedProduct:
    product = await _own_product(session, business, product_id)
    _apply(product, form)
    product.last_verdict = product.last_criterion = None  # the old result no longer describes this recipe
    await session.flush()
    return SavedProduct.model_validate(product)


@router.delete("/products/{product_id}", status_code=204)
async def delete_product(product_id: uuid.UUID, business: BusinessDep, session: SessionDep) -> None:
    await session.delete(await _own_product(session, business, product_id))


@router.post("/products/{product_id}/check")
async def check_product(
    product_id: uuid.UUID, business: BusinessDep, services: ServicesDep, session: SessionDep
) -> CheckedProduct:
    """Runs the origin check on a saved product and remembers the verdict."""
    product = await _own_product(session, business, product_id)
    if not product.materials:
        raise Unprocessable("Add the materials you use first.")
    saved = SavedProduct.model_validate(product)
    await (
        session.commit()
    )  # gives the connection back: a rules engine that has to start first needs some seconds
    result = await origin.check_origin(
        services.engine,
        origin.OriginCheckRequest(
            hs_code=saved.code,
            rule_id=saved.rule_id,
            ex_works_price=saved.ex_works_price,
            fob_price=saved.fob_price,
            net_weight_kg=saved.net_weight_kg,
            materials=saved.materials,
            operations=saved.operations,
        ),
    )
    product.last_verdict, product.last_criterion = result.verdict, result.criterion
    await session.flush()
    return CheckedProduct(product=SavedProduct.model_validate(product), result=result)


@router.get("/statements")
async def list_statements(user: UserDep, session: SessionDep) -> list[statements.StatementInfo]:
    """Empty also for a person who has no company yet."""
    rows = await session.scalars(
        select(Statement)
        .join(Business)
        .where(Business.owner_id == user.id)
        .order_by(Statement.created_at.desc())
    )
    return [statements.StatementInfo.model_validate({"id": row.id, "content": row.content}) for row in rows]


@router.post("/statements", status_code=201)
async def create_statement(
    body: statements.StatementRequest, business: BusinessDep, services: ServicesDep, session: SessionDep
) -> statements.StatementInfo:
    if body.product_id is not None:
        await _own_product(session, business, body.product_id)
    return await statements.save_statement(session, business, body, services.settings.entry_into_force)
