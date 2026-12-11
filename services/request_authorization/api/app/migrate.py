"""Bring request_auth's tables to the latest migration: `python -m app.migrate`.

Run by the chart's migration job before the API and the gRPC server start (and by the compose files'
request-auth-migrate service). Safe to run any number of times; all of it is one transaction.

Databases from before the migrations already hold revision 0001's tables, made either by the gRPC
server's old schema.sql (prod) or by this API's old create_all (dev: the same tables with other column
types). Those are stamped at 0001 without running it, and 0002 brings either shape to the one definition.
"""
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
BASELINE = "0001"
BASELINE_TABLES = {"buckets", "domains", "robots_txt_cache", "global_config"}


def migrate(database_url: str) -> None:
    cfg = Config(str(ALEMBIC_INI))
    engine = create_engine(database_url)
    try:
        with engine.begin() as conn:
            # One migrator at a time, and don't queue forever behind the running server's queries.
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('request_auth_migrate'))"))
            conn.execute(text("SET LOCAL lock_timeout = '30s'"))
            cfg.attributes["connection"] = conn
            tables = set(inspect(conn).get_table_names())
            if "alembic_version" not in tables:
                found = BASELINE_TABLES & tables
                if found == BASELINE_TABLES:
                    print(f"request_auth: tables predate the migrations; stamping them as revision {BASELINE}")
                    command.stamp(cfg, BASELINE)
                elif found:
                    raise SystemExit(f"request_auth: only some of the tables exist ({', '.join(sorted(found))}); "
                                     "not guessing what made them")
            command.upgrade(cfg, "head")
    finally:
        engine.dispose()


if __name__ == "__main__":
    migrate(os.environ["DATABASE_URL"])
