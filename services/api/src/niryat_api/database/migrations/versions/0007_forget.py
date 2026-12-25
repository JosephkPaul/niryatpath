"""A person can be deleted although one answer quotes several of their files. The statements are in ``sql/forget.sql``.

Going back keeps the corrected function, because the older one only had the mistake.

Revision ID: 0007
Revises: 0006
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILE = Path(__file__).parents[1] / "sql" / "forget.sql"


def upgrade() -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execution_options(no_parameters=True).exec_driver_sql(FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    pass
