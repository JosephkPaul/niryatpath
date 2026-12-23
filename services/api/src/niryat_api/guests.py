"""Visitors who talk to the assistant before they have an account.

A guest is a user with a made-up address. Registering turns the guest into the account, so nothing has to move. Signing
in to an account that exists already moves everything there. The worker deletes guests who never come back.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

from sqlalchemy import ColumnElement, and_, delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.base import Base, utc_now
from niryat_api.database.models import GUEST_DOMAIN, Business, Product, Statement, UsageEvent, User

#: Guests lose their work when they do not come back for so many days. Their cookie lives as long.
GUEST_DAYS = 30

_PROFILE = ("name", "iec", "address", "state", "sector")
#: What the user typed in and what the check said.
_RECIPE = [
    column.key
    for column in Product.__table__.columns
    if column.key not in ("id", "business_id", "created_at", "updated_at")
]
_NEW_NUMBER = (
    "This statement had the number {number} before you signed in, and your account had used that number already."
    " If you gave the earlier copy to anybody, replace it with this one."
)


async def note_visit(session: AsyncSession, guest: User) -> bool:
    """Every day with a visit leaves one trace, a question or this one. Returns False if today has one already."""
    today = utc_now().date()
    traces = select(UsageEvent.id).where(UsageEvent.user_id == guest.id, UsageEvent.day == today)
    if await session.scalar(traces.limit(1)):
        return False
    session.add(UsageEvent(user_id=guest.id, day=today, kind="visit", model="-"))
    return True


def is_idle(since: date) -> ColumnElement[bool]:
    """Guests without a trace since that day. Accounts never match, because they have a real address."""
    came_back = exists().where(UsageEvent.user_id == User.id, UsageEvent.day >= since)
    return and_(
        User.email.endswith(f"@{GUEST_DOMAIN}"),
        User.created_at < datetime.combine(since, time(), UTC),
        ~came_back,
    )


async def move_work(session: AsyncSession, guest: User, account: User) -> None:
    """Gives everything that the guest has to the account, and removes the guest."""
    # The lock stops answers that are still being written. What they add now would be deleted with the guest.
    if await session.get(User, guest.id, with_for_update=True, populate_existing=True) is None:
        return  # a second click was faster
    source = await session.scalar(select(Business).where(Business.owner_id == guest.id))
    target = await session.scalar(select(Business).where(Business.owner_id == account.id))
    if source and target:
        _complete(target, source)
        await _drop_copies(session, source, target)
        await _give_new_numbers(session, source, target)
        await _hand_over(session, "businesses.id", source.id, target.id)
        await session.execute(delete(Business).where(Business.id == source.id))
    await _hand_over(session, "users.id", guest.id, account.id)
    await session.execute(delete(User).where(User.id == guest.id))


def _complete(profile: Business, found: Business) -> None:
    """The profile of the account wins. The guest only fills gaps, and only if it is about the same company."""
    if profile.name and profile.name.casefold() != found.name.casefold():
        return
    for field in _PROFILE:
        setattr(profile, field, getattr(profile, field) or getattr(found, field))


async def _drop_copies(session: AsyncSession, source: Business, target: Business) -> None:
    """A product that both have stays once, and the statements about it point to the one that stays."""

    async def products_of(business: Business) -> list[Product]:
        return list(await session.scalars(select(Product).where(Product.business_id == business.id)))

    known = await products_of(target)
    for product in await products_of(source):
        if twin := next((other for other in known if _is_same(other, product)), None):
            about_it = update(Statement).where(Statement.product_id == product.id)
            await session.execute(about_it.values(product_id=twin.id))
            await session.delete(product)


def _is_same(one: Product, other: Product) -> bool:
    return all(getattr(one, key) == getattr(other, key) for key in _RECIPE)


async def _give_new_numbers(session: AsyncSession, source: Business, target: Business) -> None:
    """One exporter must never use a number twice. Statements that can keep their number do so."""

    async def statements_of(business: Business) -> list[Statement]:
        query = select(Statement).where(Statement.business_id == business.id)
        return list(await session.scalars(query.order_by(Statement.created_at)))

    used = {statement.number for statement in await statements_of(target)}
    moving = await statements_of(source)
    taken = used | {statement.number for statement in moving}
    for statement in moving:
        if (old := statement.number) in used:
            statement.number = _next_free(old, taken)
            taken.add(statement.number)
            warnings = [*statement.content["warnings"], _NEW_NUMBER.format(number=old)]
            statement.content = {**statement.content, "number": statement.number, "warnings": warnings}
    await session.flush()


def _next_free(number: str, taken: set[str]) -> str:
    """The series is the exporter code and the year: "AABCU9603R-2027-00012" is followed by "AABCU9603R-2027-00013"."""
    series = number.rpartition("-")[0] + "-"
    last = max(int(other.removeprefix(series)) for other in taken if other.startswith(series))
    return f"{series}{last + 1:05d}"


async def _hand_over(session: AsyncSession, owner: str, old: uuid.UUID, new: uuid.UUID) -> None:
    """Changes the owner in all tables that point to it. That way a table that comes later is not forgotten."""
    for table in Base.metadata.sorted_tables:
        # Moving is not a change by the user, so the times stay, and with them the order of the lists.
        times = {column: column for column in table.columns if column.onupdate}
        for column in table.columns:
            if any(key.target_fullname == owner for key in column.foreign_keys):
                await session.execute(update(table).where(column == old).values({**times, column: new}))
