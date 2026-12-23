"""Alembic environment. Dusk runs migrations itself (see dusk.db.upgrade), passing the connection
in `config.attributes["connection"]`; there is no alembic.ini and no offline (SQL script) mode."""

from __future__ import annotations

from alembic import context

from dusk.db.models import Base

config = context.config
connection = config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise RuntimeError("Dusk's migrations run through dusk.db.upgrade (or `dusk db upgrade`).")

context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    # SQLite cannot alter most of a table in place; batch mode rebuilds it instead.
    render_as_batch=True,
    # Each migration commits on its own, so a failure leaves the database at the last good one.
    transaction_per_migration=True,
    compare_type=True,
)
with context.begin_transaction():
    context.run_migrations()
