"""Dependencies of the HTTP layer: services, a database session and the signed-in user."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import Business, User
from niryat_api.errors import Forbidden, LimitReached, Unauthorized
from niryat_api.limits import public_network
from niryat_api.security import COOKIE, CSRF_HEADER, read_token
from niryat_api.services import Services

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


async def get_session(services: ServicesDep) -> AsyncIterator[AsyncSession]:
    async with services.database.session() as session:
        yield session


# scope="function" commits before the response is sent, so a client never sees "saved" for a failed commit.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def from_our_page(request: Request) -> None:
    """For routes without a body that change the cookie, because another website can call them with a plain form.

    Browsers do not send our cookie with such a form, but they would accept the new one and lose the work of a guest.
    """
    if CSRF_HEADER not in request.headers:
        raise Forbidden("This request did not come from the NiryatPath web app.")


def _token(request: Request) -> str | None:
    """A bearer token (programs) or the session cookie (our web app, which must also send the CSRF header)."""
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value:
        return value
    cookie = request.cookies.get(COOKIE)
    if cookie and request.method not in SAFE_METHODS:
        from_our_page(request)
    return cookie


async def optional_user(request: Request, services: ServicesDep, session: SessionDep) -> User | None:
    token = _token(request)
    if token is None:
        return None
    claims = read_token(token, services.settings.signing_key())
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("This account is not active.")
    if claims.is_guest and not user.is_guest:  # registered since then, and got a new session for it
        raise Unauthorized("Your session has ended. Please sign in again.")
    return user


OptionalUserDep = Annotated[User | None, Depends(optional_user)]


async def visitor(request: Request, services: ServicesDep, session: SessionDep) -> User | None:
    """For the routes that start or end a session: a session that is not valid any more counts as none."""
    try:
        return await optional_user(request, services, session)
    except Unauthorized:
        return None


VisitorDep = Annotated[User | None, Depends(visitor)]


def current_user(user: OptionalUserDep) -> User:
    if user is None:
        raise Unauthorized("Please sign in first.")
    return user


UserDep = Annotated[User, Depends(current_user)]


def limit_guests(request: Request, services: Services) -> None:
    """Accounts are not counted here, so an account is always a way to go on."""
    network = public_network(request.client.host) if request.client else None
    if network and not services.guest_limit.allow(network):
        raise LimitReached(
            "Many people on your network have used NiryatPath without an account today."
            " Create a free account to go on."
        )


def asking_user(request: Request, user: UserDep, services: ServicesDep) -> User:
    """Who asks the assistant. The daily limit of each guest is counted in the database, with the questions."""
    if user.is_guest:
        limit_guests(request, services)
    return user


AskingUserDep = Annotated[User, Depends(asking_user)]


async def current_business(request: Request, user: UserDep, session: SessionDep) -> Business:
    """Everybody can look at their business and save something, also before it has a name."""
    business = await session.scalar(select(Business).where(Business.owner_id == user.id))
    if business is None:
        business = Business(id=uuid.uuid4(), owner_id=user.id, name="")
        if request.method not in SAFE_METHODS:
            session.add(business)
            await session.flush()
    return business


BusinessDep = Annotated[Business, Depends(current_business)]
