"""Bring webcache's tables to the latest migration: `python -m app.migrate`.

Run by the chart's migration job before webcache starts (and by the compose file's webcache-migrate service).
Safe to run any number of times; on Postgres all of it is one transaction.

Databases from before the migrations (prod and dev, 2026-12-11) already hold revision 0001's tables,
made by webcache's old startup code; they are stamped at 0001 without running it. One whose tables are
older still (missing columns that startup code used to add) is refused rather than stamped.
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"
BASELINE = "0001"
# Revision 0001's tables, columns and whether each column is nullable: a database from before the
# migrations is stamped only when its tables are exactly these.
BASELINE_COLUMNS = {
    "cache_entries": {
        "id": False, "url": False, "bucket": False, "prefix": True, "content_hash": False,
        "client_name": False, "size_bytes": True, "created_at": False, "retrieved_at": True,
    },
    "bucket_configs": {
        "bucket": False, "max_entries": True, "max_total_bytes": True, "created_at": False,
        "updated_at": False,
    },
    "render_metadata": {
        "id": False, "url": False, "bucket": False, "cookies": True, "response_metadata": True,
        "updated_at": False,
    },
}


def migrate(engine: Engine) -> None:
    cfg = Config(str(ALEMBIC_INI))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            # One migrator at a time, and don't queue forever behind the running service's queries.
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('webcache_migrate'))"))
            conn.execute(text("SET LOCAL lock_timeout = '30s'"))
        cfg.attributes["connection"] = conn
        inspector = inspect(conn)
        tables = set(inspector.get_table_names())
        if "alembic_version" not in tables:
            found = BASELINE_COLUMNS.keys() & tables
            if found == BASELINE_COLUMNS.keys():
                differences = _differences_from_baseline(inspector)
                if differences:
                    raise SystemExit(
                        f"webcache: the tables differ from revision {BASELINE} ({'; '.join(differences)}), so they "
                        "are not stamped. Tables older than the baseline are brought up to it by running the "
                        "service image released before the migrations (sha-05c4e7d118c9) once; then migrate.")
                print(f"webcache: tables predate the migrations; stamping them as revision {BASELINE}")
                command.stamp(cfg, BASELINE)
            elif found:
                raise SystemExit(f"webcache: only some of the tables exist ({', '.join(sorted(found))}); "
                                 "not guessing what made them")
        command.upgrade(cfg, "head")


def _differences_from_baseline(inspector) -> list[str]:
    differences = []
    for table, expected in BASELINE_COLUMNS.items():
        actual = {c["name"]: c["nullable"] for c in inspector.get_columns(table)}
        for column in sorted(expected.keys() - actual.keys()):
            differences.append(f"{table}.{column} missing")
        for column in sorted(actual.keys() - expected.keys()):
            differences.append(f"{table}.{column} not in the baseline")
        for column in sorted(expected.keys() & actual.keys()):
            if bool(actual[column]) != expected[column]:
                differences.append(f"{table}.{column} is {'nullable' if actual[column] else 'NOT NULL'}")
    return differences


def main() -> None:
    from app.database import get_engine  # the service's own engine: DATABASE_URL, else its SQLite default

    engine = get_engine()
    try:
        migrate(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
