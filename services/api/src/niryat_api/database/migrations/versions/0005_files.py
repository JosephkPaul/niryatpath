"""PDFs of the users with their passages and answers, for the live version (folder "edge").

The statements are in ``sql/files.sql``, because the tests of the edge service use the same file. SQLite installations have
no such service, so nothing happens there.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence
from pathlib import Path

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILE = Path(__file__).parents[1] / "sql" / "files.sql"

DOWNGRADE = """
DROP POLICY own ON businesses;
ALTER TABLE businesses DISABLE ROW LEVEL SECURITY;
DROP FUNCTION forget_person, search_words;
DROP TABLE counters, sign_in_codes, file_answers, file_passages, files;
DROP FUNCTION forget_quotes, me;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM niryat_edge;
REVOKE ALL ON SCHEMA public FROM niryat_edge;
"""


def _run(statements: str) -> None:
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        # Without parameters the driver sends the whole file at once, and leaves the signs % and : alone.
        connection.execution_options(no_parameters=True).exec_driver_sql(statements)


def upgrade() -> None:
    _run(FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    _run(DOWNGRADE)
