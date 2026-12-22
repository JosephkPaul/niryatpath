"""Engine and sessions."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from niryat_api.settings import Settings


def _tune_sqlite(connection: Any, _: Any) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")  # readers do not block the writer
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


class Database:
    """Owns the connection pool. One instance per process."""

    def __init__(self, settings: Settings) -> None:
        url = settings.sqlalchemy_url
        options: dict[str, Any]
        if settings.is_postgres:
            options = {"pool_size": settings.database_pool_size, "max_overflow": 5, "pool_pre_ping": True}
            if settings.environment == "cloud":
                # A pooler in front of the database gives each transaction another connection, and a prepared
                # statement lives in only one of them.
                options["connect_args"] = {"prepare_threshold": None}
        else:
            Path(settings.state_dir).mkdir(parents=True, exist_ok=True)
            options = {"poolclass": NullPool}
        # Without this, the text of an error repeats all values, and so emails and password hashes reach the log.
        self.engine: AsyncEngine = create_async_engine(url, hide_parameters=True, **options)
        if not settings.is_postgres:
            event.listen(self.engine.sync_engine, "connect", _tune_sqlite)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """A unit of work: commits at the end, rolls back on an error.

        A connection is only taken for a transaction. So ``commit()`` in between gives it back until the next query.
        """
        async with self._sessions() as session:
            yield session
            await session.commit()

    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def close(self) -> None:
        await self.engine.dispose()
