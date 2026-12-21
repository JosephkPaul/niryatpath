"""Runs Alembic migrations from code, so that the package needs no ini file."""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Connection

from niryat_api.database.session import Database


def config(connection: Connection | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", "niryat_api:database/migrations")
    cfg.set_main_option("path_separator", "os")
    cfg.attributes["connection"] = connection
    return cfg


async def upgrade(database: Database, revision: str = "head") -> None:
    async with database.engine.begin() as connection:
        await connection.run_sync(lambda sync: command.upgrade(config(sync), revision))


async def create_revision(database: Database, message: str) -> None:
    """For developers: compare the models with the database and write a migration file."""
    async with database.engine.begin() as connection:
        await connection.run_sync(
            lambda sync: command.revision(config(sync), message=message, autogenerate=True)
        )
