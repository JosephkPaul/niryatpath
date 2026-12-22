"""What has to happen once a day, no matter how many workers run."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import structlog
from sqlalchemy import delete, select

from niryat_api.assistant.checkpoints import open_checkpointer
from niryat_api.database.base import utc_now
from niryat_api.database.models import AnswerCache, Conversation, DataRelease, RateLimit
from niryat_api.database.session import Database
from niryat_api.settings import Settings
from niryat_api.watch import check_sources

log = structlog.get_logger()
#: An approval can wait this long. After that we forget the state of the assistant, but keep the messages.
KEEP_STATE = timedelta(days=30)


async def is_due(database: Database, name: str, every: timedelta = timedelta(hours=23)) -> bool:
    """True for exactly one of all workers that ask."""
    async with database.session() as session:
        last = await session.get(DataRelease, name, with_for_update=True)
        if last and last.loaded_at > utc_now() - every:
            return False
        await session.merge(DataRelease(name=name, version="1", rows=0, loaded_at=utc_now()))
    return True


async def clean_up(settings: Settings, database: Database) -> dict[str, int]:
    """Deletes what nobody needs any more. Answers of the cache are only valid for one day anyway."""
    now = utc_now()
    async with database.session() as session:
        limits = await session.execute(
            delete(RateLimit).where(RateLimit.created_at < now - timedelta(days=1))
        )
        answers = await session.execute(
            delete(AnswerCache).where(AnswerCache.created_at < now - timedelta(days=2))
        )
        # The window is wider than a day, so that a missed run does no harm.
        quiet = select(Conversation.id).where(
            Conversation.updated_at < now - KEEP_STATE,
            Conversation.updated_at > now - KEEP_STATE - timedelta(days=7),
        )
        threads = [str(id_) for id_ in await session.scalars(quiet)]
    if threads:
        async with open_checkpointer(settings) as checkpointer:
            for thread in threads:
                await checkpointer.adelete_thread(thread)
    removed = {"limits": limits.rowcount, "answers": answers.rowcount, "states": len(threads)}  # type: ignore[attr-defined]
    log.info("cleaned_up", **removed)
    return removed


async def run_daily(settings: Settings, database: Database) -> None:
    if await is_due(database, "clean_up"):
        await clean_up(settings, database)
    if settings.watch_daily and await is_due(database, "watch"):
        await check_sources(database)


async def every_day(settings: Settings, database: Database) -> None:
    """Asks every hour, so that a computer that sleeps at night does not miss a day."""
    while True:
        try:
            await run_daily(settings, database)
        except Exception:  # for example a database restart
            log.exception("daily_work_failed")
        await asyncio.sleep(3600)
