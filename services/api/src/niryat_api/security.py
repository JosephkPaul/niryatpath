"""Passwords, session tokens and the signed-in user."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from niryat_api.errors import Unauthorized

COOKIE = "niryat_session"
#: Browsers never add this header by themselves, so its presence proves that our own page sent the request.
CSRF_HEADER = "x-niryat-client"
_ALGORITHM = "HS256"
_hasher = PasswordHasher()
#: Verified when the email is unknown, so that both cases take the same time.
_DUMMY_HASH = _hasher.hash("no such user")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, stored: str | None) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: uuid.UUID, key: str, minutes: int) -> str:
    now = datetime.now(UTC)
    claims = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=minutes), "aud": "niryat"}
    return jwt.encode(claims, key, algorithm=_ALGORITHM)


def read_token(token: str, key: str) -> uuid.UUID:
    try:
        claims = jwt.decode(
            token, key, algorithms=[_ALGORITHM], audience="niryat", options={"require": ["exp"]}
        )
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError, KeyError) as error:
        raise Unauthorized("Your session has ended. Please sign in again.") from error
