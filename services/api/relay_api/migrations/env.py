"""Alembic environment. Always driven programmatically through
relay_api.migrate, which shares an open connection via config.attributes."""

from alembic import context

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("run migrations via relay_api.migrate, not the alembic CLI")

context.configure(connection=connection, target_metadata=None)
with context.begin_transaction():
    context.run_migrations()
