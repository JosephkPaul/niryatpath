"""News found by the regulation watcher, and a schema for the tables of the Django back office.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from niryat_api.database.base import Json, UtcDateTime

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watch_events",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("source", sa.String(60), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("title", sa.String(1000), nullable=False),
        sa.Column("topics", Json, nullable=False),
        sa.Column("published_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("comment", sa.String(500), nullable=False),
        sa.Column("seen_at", UtcDateTime, nullable=False),
    )
    op.create_index("ix_watch_status_seen", "watch_events", ["status", "seen_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE SCHEMA IF NOT EXISTS backoffice")


def downgrade() -> None:
    op.drop_table("watch_events")  # the schema stays, because Django owns its content
