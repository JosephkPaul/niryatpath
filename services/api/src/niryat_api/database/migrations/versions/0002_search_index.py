"""Search index inside PostgreSQL.

SQLite installations search in memory, so nothing happens there.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;

CREATE TABLE search_documents (
    kind varchar(20) NOT NULL,
    id varchar(120) NOT NULL,
    length integer NOT NULL,
    embedding vector(384) NOT NULL,
    PRIMARY KEY (kind, id)
);
CREATE TABLE search_terms (
    kind varchar(20) NOT NULL,
    word varchar(80) NOT NULL,
    documents integer NOT NULL,
    PRIMARY KEY (kind, word)
);
CREATE TABLE search_postings (
    kind varchar(20) NOT NULL,
    word varchar(80) NOT NULL,
    id varchar(120) NOT NULL,
    count integer NOT NULL,
    PRIMARY KEY (kind, word, id) INCLUDE (count)
);
CREATE INDEX ix_search_terms_similar ON search_terms USING gin (word gin_trgm_ops);
CREATE INDEX ix_search_products_vector ON search_documents
    USING hnsw (embedding vector_cosine_ops) WHERE kind = 'products';
CREATE INDEX ix_search_passages_vector ON search_documents
    USING hnsw (embedding vector_cosine_ops) WHERE kind = 'passages';
"""


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    if _is_postgres():
        for statement in filter(str.strip, UPGRADE.split(";\n")):
            op.execute(statement)


def downgrade() -> None:
    if _is_postgres():
        op.execute("DROP TABLE search_postings, search_terms, search_documents")
