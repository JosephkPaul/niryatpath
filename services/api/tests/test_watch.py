"""The watcher stores news once, and exporters see only what a person has published."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

import httpx
from niryat_api.database.models import WatchEvent
from niryat_api.services import Services
from niryat_api.watch import check_if_due, check_sources
from sqlalchemy import select, update

FEED = """<rss><channel><item><title>EU and India sign {what}</title><link>https://example.eu/{what}</link>
<pubDate>{day}</pubDate></item></channel></rss>"""


def _feed(what: str) -> str:
    return FEED.format(what=what, day=date.today().strftime("%a, %d %b %Y 00:00:00 +0000"))


async def test_news_reach_exporters_only_after_a_review(
    services: Services, client: httpx.AsyncClient
) -> None:
    def fetch(url: str, _: Mapping[str, str]) -> str:
        if "policy.trade" in url:
            return _feed("trade agreement")
        raise httpx.ConnectError("no network in tests")

    async def news() -> list[dict[str, str]]:
        return (await client.get("/api/v1/agreement")).json()["news"]

    assert await check_sources(services.database, fetch=fetch) == 1
    assert await check_sources(services.database, fetch=fetch) == 0, "the same item must not come twice"
    assert await news() == []
    async with services.database.session() as session:
        await session.execute(update(WatchEvent).values(status="published", comment="Not in force yet."))
    shown = await news()
    assert [item["title"] for item in shown] == ["EU and India sign trade agreement"]
    assert shown[0]["comment"] == "Not in force yet."


async def test_several_workers_check_once_a_day(services: Services, monkeypatch: object) -> None:
    calls: list[int] = []

    async def fake(_: object) -> int:
        calls.append(1)
        return 0

    monkeypatch.setattr("niryat_api.watch.check_sources", fake)  # type: ignore[attr-defined]
    await check_if_due(services.database)
    await check_if_due(services.database)
    assert calls == [1]
    async with services.database.session() as session:
        assert await session.scalar(select(WatchEvent.status)) == "published"
