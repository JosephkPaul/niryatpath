"""Alembic entry point. The connection is always passed in by ``niryat_api.database.migrate``."""

from alembic import context

from niryat_api.database.models import Base

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    render_as_batch=True,  # SQLite cannot alter columns in place
    include_object=lambda obj, name, kind, reflected, _: not (reflected and kind == "table" and "checkpoint" in name),
)

with context.begin_transaction():
    context.run_migrations()
