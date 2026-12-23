"""The connection to PostgreSQL and the version of its tables."""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, make_url

# Milliseconds after which PostgreSQL gives up on a statement.
PATIENCE = 15_000


def connect(address: str, connections: int = 10) -> Engine:
    """Any PostgreSQL address. One that names another driver still gets this one."""
    url = make_url(address).set(drivername="postgresql+psycopg")
    return create_engine(
        url,
        pool_size=connections,
        max_overflow=0,
        pool_timeout=10,
        pool_pre_ping=True,
        connect_args={
            "application_name": "applybench",
            "options": f"-c statement_timeout={PATIENCE}",
        },
    )


def _scripts() -> Config:
    config = Config()
    config.set_main_option("script_location", "applybench.service:migrations")
    config.set_main_option("path_separator", "os")
    return config


def migrate(engine: Engine, revision: str = "head") -> None:
    """Brings the tables to this version of the code, or back to an earlier one."""
    config = _scripts()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if revision == "head":
            command.upgrade(config, revision)
        else:
            command.downgrade(config, revision)


def behind(engine: Engine) -> str:
    """What is wrong with the version of the tables, or nothing."""
    wanted = ScriptDirectory.from_config(_scripts()).get_current_head()
    with engine.connect() as connection:
        found = MigrationContext.configure(connection).get_current_revision()
    if found is None:
        return "the database has no tables yet"
    return "" if found == wanted else f"the tables have version {found}, this code needs {wanted}"
