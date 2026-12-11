"""Alembic environment for filecache. The database is the connection handed in through
config.attributes["connection"] (app.migrate and the tests do that), or DATABASE_URL for plain
`alembic` commands. Batch mode keeps future ALTERs working on SQLite, which filecache also runs on."""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.database import Base
from app import models  # noqa: F401  (registers the tables on Base.metadata)

target_metadata = Base.metadata

if context.config.config_file_name is not None:
    # alembic.ini's logging: "Running upgrade -> 0001" lines in the migration job's log.
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(url=os.environ["DATABASE_URL"], target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={"paramstyle": "named"}, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.connect() as connection:
        _run(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
