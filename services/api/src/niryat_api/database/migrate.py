"""Runs Alembic migrations from code, so that the package needs no ini file."""

from __future__ import annotations

import structlog
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection

from niryat_api.database.session import Database

log = structlog.get_logger()


def config(connection: Connection | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", "niryat_api:database/migrations")
    cfg.set_main_option("path_separator", "os")
    cfg.attributes["connection"] = connection
    return cfg


def _is_newer(connection: Connection) -> bool:
    known = {script.revision for script in ScriptDirectory.from_config(config()).walk_revisions()}
    return not known.issuperset(MigrationContext.configure(connection).get_current_heads())


async def upgrade(database: Database, revision: str = "head") -> None:
    """Brings the structure to what this program knows.

    A newer structure stays as it is. Migrations only add things, so an older program can work with it. That happens during
    every release, and when somebody goes back to an older version.
    """
    async with database.engine.begin() as connection:
        if await connection.run_sync(_is_newer):
            log.warning("database_is_newer")
            return
        await connection.run_sync(lambda sync: command.upgrade(config(sync), revision))


async def create_revision(database: Database, message: str) -> None:
    """For developers: compare the models with the database and write a migration file."""
    async with database.engine.begin() as connection:
        await connection.run_sync(
            lambda sync: command.revision(config(sync), message=message, autogenerate=True)
        )
