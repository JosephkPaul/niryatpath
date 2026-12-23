"""Sign-up, sign-in and the business profile."""

from __future__ import annotations

import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from niryat_api.database.models import GUEST_DOMAIN, Business, User
from niryat_api.deps import ServicesDep, SessionDep, UserDep, VisitorDep, from_our_page, limit_guests
from niryat_api.errors import Conflict, Forbidden, LimitReached, Unauthorized
from niryat_api.guests import GUEST_DAYS, move_work, note_visit
from niryat_api.language import Language
from niryat_api.routers.assistant import AssistantDep
from niryat_api.security import COOKIE, create_token, hash_password, verify_password
from niryat_api.services import Services
from niryat_api.settings import Settings

router = APIRouter(prefix="/auth", tags=["accounts"])
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    name: Text = Field(default="", description="Without one, the first part of the email is shown")
    business_name: Text = Field(default="", description="Without one, a guest keeps the name given before")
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


async def _business_of(session: AsyncSession, user: User) -> Business | None:
    business: Business | None = await session.scalar(select(Business).where(Business.owner_id == user.id))
    return business


async def _account(session: AsyncSession, user: User) -> Account:
    business = await _business_of(session, user)
    has_profile = business is not None and business.name != ""
    return Account(
        id=user.id,
        email=user.email,
        name=user.name,
        locale=user.locale,
        is_staff=user.is_staff,
        is_guest=user.is_guest,
        business=BusinessProfile.model_validate(business) if has_profile else None,
    )


def _sign_in(response: Response, user: User, settings: Settings) -> None:
    """The cookie is the only key to the work of a guest, so it lasts longer than that of an account."""
    minutes = GUEST_DAYS * 24 * 60 if user.is_guest else settings.session_minutes
    response.set_cookie(
        COOKIE,
        create_token(user.id, settings.signing_key(), minutes, is_guest=user.is_guest),
        max_age=minutes * 60,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def _brake(request: Request, services: Services, email: str) -> None:
    client = request.client.host if request.client else "unknown"
    if not all(services.sign_in_limit.allow(key) for key in (f"ip:{client}", f"email:{email.lower()}")):
        raise LimitReached("Too many attempts. Please wait a minute and try again.")


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    services: ServicesDep,
    session: SessionDep,
    visitor: VisitorDep,
) -> Account:
    """A guest becomes the account and stays the same user, so everything they did is still theirs."""
    if not services.settings.allow_signup:
        raise Forbidden("Sign-up is closed at the moment.")
    _brake(request, services, body.email)
    user = visitor if visitor and visitor.is_guest else User()
    user.email, user.password_hash = body.email.lower(), hash_password(body.password)
    user.name, user.locale = body.name or user.email.partition("@")[0], body.locale
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        raise Conflict("An account with this email already exists.") from error
    business = await _business_of(session, user)
    business_name = body.business_name or (business.name if business else "") or body.name
    if business:
        business.name = business_name
    elif business_name:
        session.add(Business(owner_id=user.id, name=business_name))
    await session.flush()
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post(
    "/guest",
    status_code=201,
    responses={200: {"model": Account, "description": "The browser has a session already"}},
    dependencies=[Depends(from_our_page)],
)
async def visit(
    request: Request,
    response: Response,
    services: ServicesDep,
    session: SessionDep,
    visitor: VisitorDep,
    locale: Language = "en",
) -> Account:
    """Lets a visitor talk to the assistant at once. Registering or signing in later keeps everything they did."""
    if visitor:
        response.status_code = 200
        return await _account(session, visitor)
    limit_guests(request, services)
    user = User(
        email=f"{uuid.uuid4().hex}@{GUEST_DOMAIN}",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        name="Guest",
        locale=locale,
    )
    session.add(user)
    await session.flush()
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    services: ServicesDep,
    session: SessionDep,
    visitor: VisitorDep,
) -> Account:
    """What a guest did before signing in moves to the account."""
    _brake(request, services, body.email)
    user = await session.scalar(select(User).where(User.email == body.email.lower()))
    if (
        not verify_password(body.password, user.password_hash if user else None)
        or user is None
        or not user.is_active
    ):
        raise Unauthorized("The email or the password is wrong.")
    if visitor and visitor.is_guest:
        await move_work(session, visitor, user)
    _sign_in(response, user, services.settings)
    return await _account(session, user)


@router.post("/logout", status_code=204, dependencies=[Depends(from_our_page)])
async def logout(response: Response, visitor: VisitorDep) -> None:
    """Not for guests, because nobody could open their work again. They save it with an account, or delete it."""
    if visitor and visitor.is_guest:
        raise Conflict(
            "You are a guest, so nobody could open your work again. Create a free account to keep it, or delete your work."
        )
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
async def me(user: UserDep, response: Response, services: ServicesDep, session: SessionDep) -> Account:
    if user.is_guest and await note_visit(session, user):
        _sign_in(response, user, services.settings)  # the work of guests stays as long as they come back
    return await _account(session, user)


@router.put("/me/business")
async def update_business(body: BusinessProfile, user: UserDep, session: SessionDep) -> Account:
    business = await _business_of(session, user)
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
