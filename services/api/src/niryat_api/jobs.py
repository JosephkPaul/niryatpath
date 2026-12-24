"""Background jobs in the database.

A table is enough as a queue for this load, and it needs no extra server. On PostgreSQL several workers can claim
jobs at the same time, because ``FOR UPDATE SKIP LOCKED`` lets each one skip rows that another worker has locked.
"""

from __future__ import annotations

import asyncio
import math
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.base import utc_now
from niryat_api.database.models import Job
from niryat_api.plans.service import create_plan
from niryat_api.services import Services
from niryat_api.settings import Settings

log = structlog.get_logger()
#: Gets the services, the user who ordered the job, and the payload.
Handler = Callable[[Services, uuid.UUID, dict[str, Any]], Awaitable[dict[str, Any]]]

HANDLERS: dict[str, Handler] = {"export_plan": create_plan}
MAX_ATTEMPTS = 3
#: A worker that dies keeps its job for this long. After that another worker may take it.
LEASE = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class Outcome:
    job_id: uuid.UUID
    status: Literal["done", "queued", "failed"]
    #: A queued job wants to run again after this time.
    wait_s: int = 0


def enqueue(session: AsyncSession, user_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> Job:
    job = Job(id=uuid.uuid4(), user_id=user_id, kind=kind, payload=payload)
    session.add(job)
    return job


async def announce(settings: Settings, job_id: uuid.UUID, delay_s: int = 0) -> bool:
    """Wake the function that runs jobs. Without a queue there is nothing to do, because a worker is watching.

    Call it after the commit. A lost message is no disaster: the job is still in the table, and the daily run finds it.
    """
    if not settings.job_queue_url:
        return True
    from niryat_api.cloud import queue

    try:
        await asyncio.to_thread(queue.send, settings.job_queue_url, job_id, delay_s)
    except Exception:
        log.exception("job_not_announced", job=str(job_id))
        return False
    return True


async def overdue(services: Services, older_than: timedelta = timedelta(hours=1)) -> list[uuid.UUID]:
    """Jobs that should have started long ago."""
    waiting = Job.status.in_(["queued", "running"])
    async with services.database.session() as session:
        found = await session.scalars(select(Job.id).where(waiting, Job.run_after < utc_now() - older_than))
        return list(found)


async def _claim(session: AsyncSession, job_id: uuid.UUID | None) -> Job | None:
    query = select(Job).where(
        or_(Job.status == "queued", Job.status == "running"), Job.run_after <= utc_now()
    )
    if job_id is not None:
        query = query.where(Job.id == job_id)
    job = await session.scalar(query.order_by(Job.created_at).limit(1).with_for_update(skip_locked=True))
    if job is not None and job.attempts >= MAX_ATTEMPTS:
        # The last attempt could not even write down an error. So the program itself was stopped: no time or no memory.
        job.status, job.error, job.finished_at = (
            "failed",
            "The program was stopped during the work.",
            utc_now(),
        )
    elif job is not None:
        job.status, job.attempts, job.run_after = "running", job.attempts + 1, utc_now() + LEASE
    return job


async def _not_yet(session: AsyncSession, job_id: uuid.UUID) -> Outcome | None:
    """A message can arrive while another function has the job, or before a pause is over. That function may still die, so
    the job needs one more message later."""
    job = await session.get(Job, job_id)
    if job is None or job.status not in ("queued", "running"):
        return None
    return Outcome(job_id, "queued", max(1, math.ceil((job.run_after - utc_now()).total_seconds())))


async def run_next(services: Services, job_id: uuid.UUID | None = None) -> Outcome | None:
    """Runs one job. Returns None when there is nothing to do."""
    async with services.database.session() as session:
        job = await _claim(session, job_id)
        if job is None:
            return await _not_yet(session, job_id) if job_id else None
        if job.status == "failed":
            log.error("job_given_up", job=str(job.id), attempts=job.attempts)
            return Outcome(job.id, "failed")
        claimed, user, kind, payload, attempts = job.id, job.user_id, job.kind, job.payload, job.attempts
    result, error = None, None
    try:
        result = await HANDLERS[kind](services, user, payload)
    except Exception as failure:  # any failure must end up in the job, not in a dead worker
        log.exception("job_failed", job=str(claimed), attempt=attempts)
        error = f"{type(failure).__name__}: {failure}"[:500]
    async with services.database.session() as session:
        done = await session.get_one(Job, claimed)
        done.result, done.error = result, error
        if error is not None and attempts < MAX_ATTEMPTS:
            wait_s = 10 * 4**attempts
            done.status, done.run_after = "queued", utc_now() + timedelta(seconds=wait_s)
            return Outcome(claimed, "queued", wait_s)
        done.status, done.finished_at = "done" if error is None else "failed", utc_now()
        return Outcome(claimed, "done" if error is None else "failed")


async def work_forever(services: Services, idle_seconds: float = 2.0) -> None:
    while True:
        try:
            busy = await run_next(services) is not None
        except Exception:  # for example a database restart
            log.exception("worker_error")
            busy = False
        if not busy:
            await asyncio.sleep(idle_seconds)
