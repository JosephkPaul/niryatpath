"""People decide whether their chats may be read. The statements are in ``sql/choice.sql``.

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILE = Path(__file__).parents[1] / "sql" / "choice.sql"


def _run(statements: str) -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execution_options(no_parameters=True).exec_driver_sql(statements)


def upgrade() -> None:
    _run(FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    _run("DROP VIEW readable_chats; ALTER TABLE file_answers DROP COLUMN readable; DROP TABLE chat_choices")
