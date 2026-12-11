"""Bring vidcache's tables to the latest migration: `python -m app.migrate` [--config <file>].

Run by the chart's migration job before vidcache starts (and by the compose file's vidcache-migrate service).
Safe to run any number of times; on Postgres all of it is one transaction.

Databases from before the migrations (prod and dev, 2026-12-11) already hold revision 0001's tables,
made by vidcache's old startup code; they are stamped at 0001 without running it. One whose tables are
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
    "videos": {
        "hash": False, "phash": True, "file_path": False, "bucket": False, "prefix": True,
        "size_bytes": True, "duration_s": True, "mime_type": True, "filename": True, "created_at": False,
        "retrieved_at": False, "source_url": True, "meta_json": True, "client_name": True,
    },
    "url_map": {
        "id": False, "url": False, "hash": False, "seen_at": False,
    },
}


def migrate(engine: Engine) -> None:
    cfg = Config(str(ALEMBIC_INI))
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            # One migrator at a time, and don't queue forever behind the running service's queries.
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('vidcache_migrate'))"))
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
                        f"vidcache: the tables differ from revision {BASELINE} ({'; '.join(differences)}), so they "
                        "are not stamped. Tables older than the baseline are brought up to it by running the "
                        "service image released before the migrations (sha-05c4e7d118c9) once; then migrate.")
                print(f"vidcache: tables predate the migrations; stamping them as revision {BASELINE}")
                command.stamp(cfg, BASELINE)
            elif found:
                raise SystemExit(f"vidcache: only some of the tables exist ({', '.join(sorted(found))}); "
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
    import argparse
    import os

    from app.config import load_config
    from app.database import get_engine

    parser = argparse.ArgumentParser(description="apply vidcache's migrations")
    parser.add_argument("--config", default="/config/config.yaml",
                        help="the service's YAML config (read only when DATABASE_URL is unset)")
    args = parser.parse_args()
    # The same database the service uses: DATABASE_URL, else the config's database_url or db_path.
    url = os.environ.get("DATABASE_URL")
    if not url:
        index = load_config(args.config).index
        url = index.database_url or f"sqlite:///{index.db_path}"
    engine = get_engine(url)
    try:
        migrate(engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
