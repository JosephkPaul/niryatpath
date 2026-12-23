"""Background jobs in the database, and the daily cleaning.

A table is enough as a queue for this load, and it needs no extra server. On PostgreSQL several workers can claim
jobs at the same time, because ``FOR UPDATE SKIP LOCKED`` lets each one skip rows that another worker has locked.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.assistant.checkpoints import open_checkpointer
from niryat_api.assistant.service import Assistant
from niryat_api.database.base import utc_now
from niryat_api.database.models import Job, User
from niryat_api.guests import GUEST_DAYS, is_idle
from niryat_api.plans.service import create_plan
from niryat_api.services import Services

log = structlog.get_logger()
Handler = Callable[[Services, dict[str, Any]], Awaitable[dict[str, Any]]]

HANDLERS: dict[str, Handler] = {"export_plan": create_plan}
MAX_ATTEMPTS = 3
#: A worker that dies keeps its job for this long. After that another worker may take it.
LEASE = timedelta(minutes=15)
CLEANING_INTERVAL = timedelta(days=1)
#: So many guests are deleted with one connection to the saved states of the assistant.
PORTION = 100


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


async def _forget_guest(services: Services, assistant: Assistant, guest_id: uuid.UUID, since: date) -> bool:
    """Another worker may be faster, or the guest comes back. So the last statement looks at everything again."""
    still_idle = (User.id == guest_id, is_idle(since))
    async with services.database.session() as session:
        guest = await session.scalar(select(User).where(*still_idle).with_for_update(skip_locked=True))
        if guest is None:
            return False
        await assistant.forget(session, guest)
        gone = await session.execute(delete(User).where(*still_idle).returning(User.id))
        return gone.scalar() is not None


async def forget_guests(services: Services) -> bool:
    """Deletes guests who have not come back, with all their work. Returns False when there is nothing left to do.

    Each guest has a short transaction of its own, so nobody else has to wait for the cleaning.
    """
    since = utc_now().date() - timedelta(days=GUEST_DAYS)
    async with services.database.session() as session:
        idle = list(await session.scalars(select(User.id).where(is_idle(since)).limit(PORTION)))
    if not idle:
        return False
    count = 0
    # The worker can be a process of its own, without the assistant of the API.
    async with open_checkpointer(services.settings) as states:
        # In a thread, because the clients for the language model take a second or two to prepare.
        assistant = await asyncio.to_thread(Assistant, services, states)
        for guest_id in idle:
            try:
                count += await _forget_guest(services, assistant, guest_id, since)
            except Exception:  # one guest must not stop the others, and tomorrow is another try
                log.exception("guest_not_deleted", user=str(guest_id))
    log.info("guests_deleted", count=count)
    return count > 0


async def _clean_daily(services: Services) -> None:
    """A laptop is rarely on for a whole day, so the first cleaning comes with the start."""
    while True:
        try:
            while await forget_guests(services):
                pass
        except Exception:  # for example a database restart
            log.exception("cleaning_failed")
        await asyncio.sleep(CLEANING_INTERVAL.total_seconds())


async def work_forever(services: Services, idle_seconds: float = 2.0) -> None:
    """A long cleaning must not hold up the jobs, so both run side by side."""
    async with asyncio.TaskGroup() as tasks:
        tasks.create_task(_run_jobs(services, idle_seconds))
        tasks.create_task(_clean_daily(services))


async def _run_jobs(services: Services, idle_seconds: float) -> None:
    while True:
        try:
            busy = await run_next(services)
        except Exception:  # for example a database restart
            log.exception("worker_error")
            busy = False
        if not busy:
            await asyncio.sleep(idle_seconds)
