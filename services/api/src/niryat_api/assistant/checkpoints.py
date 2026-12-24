"""Where LangGraph keeps the state of a conversation, so that an approval can arrive hours later."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy import make_url

from niryat_api.settings import Settings


def libpq_address(settings: Settings) -> str:
    """For PostgreSQL's own library. It wants every special character of the password encoded, SQLAlchemy forgives some."""
    address = make_url(settings.sqlalchemy_url).set(drivername="postgresql")
    return address.render_as_string(hide_password=False)


@asynccontextmanager
async def open_checkpointer(settings: Settings) -> AsyncIterator[BaseCheckpointSaver[Any]]:
    if settings.is_postgres:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        options = {"autocommit": True, "prepare_threshold": None, "row_factory": dict_row}
        pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
            libpq_address(settings),
            min_size=0,
            max_size=4,
            kwargs=options,
            check=AsyncConnectionPool.check_connection,  # the server may have closed it while we were asleep
            open=False,
        )
        async with pool:
            saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
            if settings.migrate_on_start:
                await saver.setup()
            yield saver
    else:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        async with AsyncSqliteSaver.from_conn_string(str(settings.state_dir / "assistant.db")) as sqlite:
            yield sqlite
