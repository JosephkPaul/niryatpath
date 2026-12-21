"""Background jobs in the database.

A table is enough as a queue for this load, and it needs no extra server. On PostgreSQL several workers can claim
jobs at the same time, because ``FOR UPDATE SKIP LOCKED`` lets each one skip rows that another worker has locked.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.base import utc_now
from niryat_api.database.models import Job
from niryat_api.plans.service import create_plan
from niryat_api.services import Services

log = structlog.get_logger()
Handler = Callable[[Services, dict[str, Any]], Awaitable[dict[str, Any]]]

HANDLERS: dict[str, Handler] = {"export_plan": create_plan}
MAX_ATTEMPTS = 3
#: A worker that dies keeps its job for this long. After that another worker may take it.
LEASE = timedelta(minutes=15)


def enqueue(session: AsyncSession, user_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> Job:
    job = Job(id=uuid.uuid4(), user_id=user_id, kind=kind, payload=payload)
    session.add(job)
    return job


async def _claim(session: AsyncSession, job_id: uuid.UUID | None) -> Job | None:
    query = select(Job).where(
        or_(Job.status == "queued", Job.status == "running"), Job.run_after <= utc_now()
    )
    if job_id is not None:
        query = query.where(Job.id == job_id)
    job = await session.scalar(query.order_by(Job.created_at).limit(1).with_for_update(skip_locked=True))
    if job is not None:
        job.status, job.attempts, job.run_after = "running", job.attempts + 1, utc_now() + LEASE
    return job


async def run_next(services: Services, job_id: uuid.UUID | None = None) -> bool:
    """Runs one job. Returns False when there is nothing to do."""
    async with services.database.session() as session:
        job = await _claim(session, job_id)
        if job is None:
            return False
        claimed, kind, payload, attempts = job.id, job.kind, job.payload, job.attempts
    result, error = None, None
    try:
        result = await HANDLERS[kind](services, payload)
    except Exception as failure:  # any failure must end up in the job, not in a dead worker
        log.exception("job_failed", job=str(claimed), attempt=attempts)
        error = f"{type(failure).__name__}: {failure}"[:500]
    async with services.database.session() as session:
        done = await session.get_one(Job, claimed)
        if error is None:
            done.status, done.result, done.error, done.finished_at = "done", result, None, utc_now()
        elif attempts < MAX_ATTEMPTS:
            done.status, done.error, done.run_after = (
                "queued",
                error,
                utc_now() + timedelta(seconds=10 * 4**attempts),
            )
        else:
            done.status, done.error, done.finished_at = "failed", error, utc_now()
    return True


async def work_forever(services: Services, idle_seconds: float = 2.0) -> None:
    while True:
        try:
            busy = await run_next(services)
        except Exception:  # for example a database restart
            log.exception("worker_error")
            busy = False
        if not busy:
            await asyncio.sleep(idle_seconds)
