"""Stores what the watcher finds, for the people in the back office."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import date, timedelta

import httpx
import structlog
from sqlalchemy import select
from tradecore import watch

from niryat_api.database.base import utc_now
from niryat_api.database.models import DataRelease, WatchEvent
from niryat_api.database.session import Database

log = structlog.get_logger()
INTERVAL = timedelta(hours=24)


def _fetch(url: str, parameters: Mapping[str, str]) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (compatible; niryatpath-watch/1.0)"}
    response = httpx.get(url, params=dict(parameters), headers=headers, timeout=60, follow_redirects=True)
    return response.raise_for_status().text


async def check_sources(database: Database, days: int = 30, fetch: watch.Fetch = _fetch) -> int:
    """Look for news of the last days. Returns how many items are new."""
    since = date.today() - timedelta(days=days)

    def failed(source: str, error: Exception) -> None:
        log.warning("watch_source_failed", source=source, error=str(error)[:200])

    items = await asyncio.to_thread(watch.collect, fetch, since, failed)
    async with database.session() as session:
        known = set(
            await session.scalars(select(WatchEvent.id).where(WatchEvent.id.in_([i.id for i in items])))
        )
        new = [item for item in items if item.id not in known]
        for item in new:
            session.add(
                WatchEvent(
                    id=item.id,
                    source=item.source,
                    url=item.url,
                    title=item.title[:1000],
                    topics=list(item.topics),
                    published_on=item.published_on,
                )
            )
    log.info("watch_done", found=len(items), new=len(new))
    return len(new)


async def check_if_due(database: Database) -> None:
    """Once a day, no matter how many workers ask."""
    async with database.session() as session:
        last = await session.get(DataRelease, "watch", with_for_update=True)
        if last and last.loaded_at > utc_now() - INTERVAL:
            return
        await session.merge(DataRelease(name="watch", version="1", rows=0, loaded_at=utc_now()))
    await check_sources(database)


async def watch_forever(database: Database) -> None:
    while True:
        try:
            await check_if_due(database)
        except Exception:  # for example a database restart
            log.exception("watch_error")
        await asyncio.sleep(3600)
