"""Runs migrations over the connection it is given, one process at a time."""

from alembic import context
from sqlalchemy import func, select

from applybench.service.tables import Base

# Any number will do, as long as nothing else in the database takes the same one.
LOCK = 5_019_400

connection = context.config.attributes["connection"]
context.configure(connection=connection, target_metadata=Base.metadata)
with context.begin_transaction():
    # Whoever comes second waits here and then finds nothing left to do.
    connection.execute(select(func.pg_advisory_xact_lock(LOCK)))
    context.run_migrations()
