"""Functions for the clean-up at night of the live version (folder "edge"). The statements are in ``sql/night.sql``.

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILE = Path(__file__).parents[1] / "sql" / "night.sql"


def _run(statements: str) -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execution_options(no_parameters=True).exec_driver_sql(statements)


def upgrade() -> None:
    _run(FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    _run("DROP FUNCTION forget_old_uploads, known_files")
