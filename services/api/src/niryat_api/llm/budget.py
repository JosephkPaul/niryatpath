"""An emergency brake for the bill: a daily budget for all users together."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import UsageEvent
from niryat_api.settings import Settings


async def spent_today(session: AsyncSession, day: date | None = None) -> float:
    today = day or datetime.now(UTC).date()
    return float(
        await session.scalar(select(func.sum(UsageEvent.cost_usd)).where(UsageEvent.day == today)) or 0
    )


async def is_spent(settings: Settings, session: AsyncSession) -> bool:
    """When the budget is gone, rules and templates answer until midnight UTC. They are free and always correct."""
    limit = settings.daily_budget_usd
    return limit > 0 and await spent_today(session) >= limit
