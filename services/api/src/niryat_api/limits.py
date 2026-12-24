"""Protection against password guessing. The counters live in the database, so many instances share one limit."""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite

from niryat_api.database.models import RateLimit
from niryat_api.database.session import Database


class Limiter:
    """A sliding window: the hits of this window, plus the part of the last window that still counts.

    Every call opens its own transaction. Otherwise a wrong password would roll back the very hit that it caused.
    """

    def __init__(self, database: Database, secret: str) -> None:
        self._database = database
        self._secret = secret.encode()

    def _name(self, key: str) -> str:
        """Keys contain addresses of people, so only a keyed hash is stored."""
        return hmac.new(self._secret, key.encode(), hashlib.sha256).hexdigest()[:40]

    async def allow(self, key: str, *, limit: int, seconds: int = 300, now: float | None = None) -> bool:
        moment = time.time() if now is None else now
        window, passed = divmod(moment, seconds)
        name, number = self._name(key), int(window)
        async with self._database.session() as session:
            dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
            hit = dialect.insert(RateLimit).values(key=name, window=number, hits=1)
            count = await session.scalar(
                hit.on_conflict_do_update(
                    index_elements=["key", "window"], set_={"hits": RateLimit.hits + 1}
                ).returning(RateLimit.hits)
            )
            before = await session.scalar(
                select(RateLimit.hits).where(RateLimit.key == name, RateLimit.window == number - 1)
            )
        return (count or 0) + (before or 0) * (1 - passed / seconds) <= limit


def client_address(request: Request, header: str) -> str:
    """Behind a proxy, every connection comes from the proxy. It passes the real address on in a header."""
    forwarded = request.headers.get(header, "") if header else ""
    if address := forwarded.rpartition(",")[2].strip():
        return address
    return request.client.host if request.client else "unknown"
