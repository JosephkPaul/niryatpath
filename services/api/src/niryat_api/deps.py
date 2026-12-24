"""Dependencies of the HTTP layer: services, a database session and the signed-in user."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import Business, User
from niryat_api.errors import Forbidden, NotFound, Unauthorized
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


def _token(request: Request) -> str | None:
    """A bearer token (programs) or the session cookie (our web app, which must also send the CSRF header)."""
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value:
        return value
    cookie = request.cookies.get(COOKIE)
    if cookie and request.method not in SAFE_METHODS and CSRF_HEADER not in request.headers:
        raise Forbidden("This request did not come from the NiryatPath web app.")
    return cookie


async def optional_user(request: Request, services: ServicesDep, session: SessionDep) -> User | None:
    token = _token(request)
    if token is None:
        return None
    user = await session.get(User, read_token(token, services.settings.signing_key()))
    if user is None or not user.is_active:
        raise Unauthorized("This account is not active.")
    # Gives the connection back. Many requests go on in transactions of their own, and if ten of them each kept a first
    # connection while they wait for a second one, the pool would be empty and all of them would wait for each other.
    await session.commit()
    return user


OptionalUserDep = Annotated[User | None, Depends(optional_user)]


def current_user(user: OptionalUserDep) -> User:
    if user is None:
        raise Unauthorized("Please sign in first.")
    return user


UserDep = Annotated[User, Depends(current_user)]


async def current_business(user: UserDep, session: SessionDep) -> Business:
    business = await session.scalar(select(Business).where(Business.owner_id == user.id))
    if business is None:
        raise NotFound("Add your business profile first.")
    return business


BusinessDep = Annotated[Business, Depends(current_business)]
