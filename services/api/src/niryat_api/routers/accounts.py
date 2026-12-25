"""Sign-up, sign-in and the business profile."""

from __future__ import annotations

import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.compute import compute
from niryat_api.database.models import GUEST_DOMAIN, Business, User
from niryat_api.deps import ServicesDep, SessionDep, UserDep
from niryat_api.errors import Conflict, Forbidden, LimitReached, Unauthorized
from niryat_api.language import Language
from niryat_api.limits import client_address
from niryat_api.routers.assistant import AssistantDep
from niryat_api.security import COOKIE, create_token, hash_password, verify_password
from niryat_api.services import Services
from niryat_api.settings import Settings

router = APIRouter(prefix="/auth", tags=["accounts"])
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    business_name: Text = ""
    locale: Language = "en"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class BusinessProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    iec: Annotated[
        str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^([A-Za-z0-9]{10})?$")
    ] = ""
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    state: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    sector: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""


class Account(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    locale: str
    is_staff: bool
    is_guest: bool = Field(description="A visitor who has not chosen an email and a password yet")
    business: BusinessProfile | None


async def _account(session: AsyncSession, user: User) -> Account:
    business = await session.scalar(select(Business).where(Business.owner_id == user.id))
    return Account(
        id=user.id,
        email=user.email,
        name=user.name,
        locale=user.locale,
        is_staff=user.is_staff,
        is_guest=user.is_guest,
        business=BusinessProfile.model_validate(business) if business else None,
    )


def _sign_in(response: Response, user: User, settings: Settings) -> None:
    response.set_cookie(
        COOKIE,
        create_token(user.id, settings.signing_key(), settings.session_minutes),
        max_age=settings.session_minutes * 60,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


async def _brake(request: Request, services: Services, email: str = "") -> None:
    """Visitors have no email. A shared counter for all of them would lock everybody out after a few."""
    settings = services.settings
    address = client_address(request, settings.client_ip_header)
    limits = {f"ip:{address}": settings.sign_in_limit_address}
    if email:
        limits[f"email:{email.lower()}"] = settings.sign_in_limit_email
    # Both counters go up every time, so nobody can use one to hide from the other.
    allowed = [await services.limiter.allow(key, limit=limit) for key, limit in limits.items()]
    if not all(allowed):
        raise LimitReached("Too many attempts. Please wait five minutes and try again.")


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest, request: Request, response: Response, services: ServicesDep, session: SessionDep
) -> Account:
    if not services.settings.allow_signup:
        raise Forbidden("Sign-up is closed at the moment.")
    await _brake(request, services, body.email)
    password_hash = await compute(hash_password, body.password)
    user = User(
        email=body.email.lower(),
        password_hash=password_hash,
        name=body.name,
        locale=body.locale,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        raise Conflict("An account with this email already exists.") from error
    session.add(Business(owner_id=user.id, name=body.business_name or body.name))
    await session.flush()
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post("/guest", status_code=201)
async def visit(
    request: Request, response: Response, services: ServicesDep, session: SessionDep, locale: Language = "en"
) -> Account:
    """Lets a visitor talk to the assistant at once. Registering later keeps everything they did."""
    if not services.settings.allow_signup:
        raise Forbidden("Sign-up is closed at the moment.")
    await _brake(request, services)
    password_hash = await compute(hash_password, secrets.token_urlsafe(32))
    user = User(
        email=f"{uuid.uuid4().hex}@{GUEST_DOMAIN}",
        password_hash=password_hash,
        name="Guest",
        locale=locale,
    )
    session.add(user)
    await session.flush()
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post("/login")
async def login(
    body: LoginRequest, request: Request, response: Response, services: ServicesDep, session: SessionDep
) -> Account:
    await _brake(request, services, body.email)
    user = await session.scalar(select(User).where(User.email == body.email.lower()))
    stored = user.password_hash if user else None
    await session.commit()  # gives the connection back, because the check may have to wait in line
    is_right = await compute(verify_password, body.password, stored)
    if not is_right or user is None or not user.is_active:
        raise Unauthorized("The email or the password is wrong.")
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
async def me(user: UserDep, session: SessionDep) -> Account:
    return await _account(session, user)


@router.put("/me/business")
async def update_business(body: BusinessProfile, user: UserDep, session: SessionDep) -> Account:
    business = await session.scalar(select(Business).where(Business.owner_id == user.id))
    if business is None:
        business = Business(owner_id=user.id)
        session.add(business)
    for field, value in body.model_dump().items():
        setattr(business, field, value)
    await session.flush()
    return await _account(session, user)


@router.delete("/me", status_code=204)
async def delete_account(
    user: UserDep, session: SessionDep, assistant: AssistantDep, response: Response
) -> None:
    """Deletes the account with everything that belongs to it."""
    await assistant.forget(session, user)
    await session.delete(user)
    response.delete_cookie(COOKIE, path="/")
