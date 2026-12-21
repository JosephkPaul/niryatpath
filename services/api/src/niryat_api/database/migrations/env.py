"""Alembic entry point. The connection is always passed in by ``niryat_api.database.migrate``."""

from alembic import context

from niryat_api.database.models import Base

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    render_as_batch=True,  # SQLite cannot alter columns in place
    # Tables that are not in the models: LangGraph's checkpoints and the search index of PostgreSQL.
    include_object=lambda obj, name, kind, reflected, _: not (
        reflected and kind == "table" and ("checkpoint" in name or name.startswith("search_"))
    ),
)

with context.begin_transaction():
    context.run_migrations()
