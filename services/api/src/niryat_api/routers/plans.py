"""Export plans run in the background, because a crew of agents can need several minutes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from niryat_api.database.models import Job
from niryat_api.deps import ServicesDep, SessionDep, UserDep
from niryat_api.errors import LimitReached, NotFound
from niryat_api.jobs import announce, enqueue
from niryat_api.plans.schemas import PlanDocument, PlanRequest
from niryat_api.services import Services

router = APIRouter(prefix="/my/plans", tags=["my business"])
MAX_OPEN = 3


class PlanInfo(BaseModel):
    id: uuid.UUID
    status: Literal["queued", "running", "done", "failed"]
    product_code: str
    product_name: str
    product_name_hi: str | None
    destination: str
    created_at: datetime
    document: PlanDocument | None


def _info(job: Job, services: Services, *, full: bool) -> PlanInfo:
    code = job.payload["product_code"]
    product = services.products.get(code)
    return PlanInfo.model_validate(
        {
            "id": job.id,
            "status": job.status,
            "product_code": code,
            "product_name": product.name if product else f"HS {code}",
            "product_name_hi": product.name_hi if product else None,
            "destination": job.payload["destination"],
            "created_at": job.created_at,
            "document": job.result if full else None,
        }
    )


@router.post("", status_code=202)
async def order_plan(body: PlanRequest, user: UserDep, services: ServicesDep) -> PlanInfo:
    if services.products.get(body.product_code) is None:
        raise NotFound("There is no such product group in the EU tariff.")
    open_jobs = (
        select(func.count())
        .select_from(Job)
        .where(Job.user_id == user.id, Job.status.in_(["queued", "running"]))
    )
    # An own transaction, because whoever hears of the job must already find it in the table.
    async with services.database.session() as session:
        if (await session.scalar(open_jobs) or 0) >= MAX_OPEN:
            raise LimitReached("Please wait until your other plans are ready.")
        job = enqueue(session, user.id, "export_plan", body.model_dump(mode="json"))
    await announce(services.settings, job.id)
    return _info(job, services, full=False)


@router.get("")
async def list_plans(user: UserDep, services: ServicesDep, session: SessionDep) -> list[PlanInfo]:
    query = (
        select(Job).where(Job.user_id == user.id, Job.kind == "export_plan").order_by(Job.created_at.desc())
    )
    return [_info(job, services, full=False) for job in await session.scalars(query.limit(50))]


@router.get("/{plan_id}")
async def get_plan(plan_id: uuid.UUID, user: UserDep, services: ServicesDep, session: SessionDep) -> PlanInfo:
    job = await session.get(Job, plan_id)
    if job is None or job.user_id != user.id:
        raise NotFound("This plan does not exist.")
    return _info(job, services, full=True)
