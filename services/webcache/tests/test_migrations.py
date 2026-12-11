"""webcache's migrations (app.migrate) are the only definition of its tables.

SQLite (always): a new database migrates to the models; a database made by the old startup code is
stamped without changes and keeps its rows; tables older than the baseline, or only some of them, are
refused. Postgres (TEST_POSTGRES_URL, which CI sets): a new database ends exactly like prod's tables
(tests/fixtures/schema_prod_2026_12_11.sql, pg_dump --schema-only of prod), and prod's tables are
stamped without any change and keep their rows.
"""
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.database import Base
from app import models  # noqa: F401  (registers the tables)
from app.migrate import BASELINE, BASELINE_COLUMNS, migrate

PROD_SCHEMA = Path(__file__).parent / "fixtures" / "schema_prod_2026_12_11.sql"
NOW = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)
ROWS = [
    ("cache_entries", dict(url="https://example.com/a", bucket="default", content_hash="0" * 64, client_name="test",
                           size_bytes=10, created_at=NOW)),
    ("bucket_configs", dict(bucket="default", max_entries=5, created_at=NOW, updated_at=NOW)),
    ("render_metadata", dict(url="https://example.com/a", bucket="default", cookies=[{"name": "a"}],
                             response_metadata={"status": 200}, updated_at=NOW)),
]
# A column the old startup code added later, to make a database older than the baseline.
LATE_COLUMN = ("cache_entries", "size_bytes")
# A column whose nullability the old startup code changed (older databases have it the other way round).
FLIPPED_COLUMN = ("cache_entries", "prefix")


def model_diffs(conn):
    return compare_metadata(MigrationContext.configure(conn), Base.metadata)


def version(conn):
    return conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def insert_rows(conn):
    for table, values in ROWS:
        conn.execute(Base.metadata.tables[table].insert().values(**values))


def row_counts(conn):
    return {table: conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() for table in BASELINE_COLUMNS}


def sqlite_schema(conn):
    return sorted(conn.execute(text(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'alembic%' AND name NOT LIKE 'sqlite_%'"
    )).all())


@pytest.fixture
def sqlite_engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    yield engine
    engine.dispose()


def test_new_sqlite_database_matches_the_models(sqlite_engine):
    migrate(sqlite_engine)
    with sqlite_engine.connect() as conn:
        assert version(conn) == BASELINE
        assert model_diffs(conn) == []
        assert set(inspect(conn).get_table_names()) == set(BASELINE_COLUMNS) | {"alembic_version"}


def test_running_again_changes_nothing(sqlite_engine):
    migrate(sqlite_engine)
    with sqlite_engine.begin() as conn:
        insert_rows(conn)
        before = sqlite_schema(conn), row_counts(conn)
    migrate(sqlite_engine)
    with sqlite_engine.connect() as conn:
        assert (sqlite_schema(conn), row_counts(conn)) == before
        assert version(conn) == BASELINE


def test_tables_from_the_old_startup_code_are_stamped_unchanged(sqlite_engine):
    Base.metadata.create_all(sqlite_engine)  # what the service did at startup before the migrations
    with sqlite_engine.begin() as conn:
        insert_rows(conn)
        before = sqlite_schema(conn), row_counts(conn)
    migrate(sqlite_engine)
    with sqlite_engine.connect() as conn:
        assert version(conn) == BASELINE
        assert (sqlite_schema(conn), row_counts(conn)) == before


def test_tables_older_than_the_baseline_are_refused(sqlite_engine):
    Base.metadata.create_all(sqlite_engine)
    table, column = LATE_COLUMN
    with sqlite_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
    with pytest.raises(SystemExit, match=f"{table}.{column} missing"):
        migrate(sqlite_engine)
    with sqlite_engine.connect() as conn:
        assert "alembic_version" not in inspect(conn).get_table_names()


def test_a_column_the_baseline_lacks_is_refused(sqlite_engine):
    Base.metadata.create_all(sqlite_engine)
    table = sorted(BASELINE_COLUMNS)[0]
    with sqlite_engine.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN lookup_time DATETIME"))
    with pytest.raises(SystemExit, match=f"{table}.lookup_time not in the baseline"):
        migrate(sqlite_engine)


def test_a_column_with_other_nullability_is_refused(sqlite_engine):
    table, column = FLIPPED_COLUMN
    old = MetaData()
    for t in Base.metadata.sorted_tables:
        t.to_metadata(old)
    flipped = old.tables[table].c[column]
    flipped.nullable = not flipped.nullable
    old.create_all(sqlite_engine)
    with pytest.raises(SystemExit, match=f"{table}.{column} is"):
        migrate(sqlite_engine)
    with sqlite_engine.connect() as conn:
        assert "alembic_version" not in inspect(conn).get_table_names()


def test_some_tables_missing_is_refused(sqlite_engine):
    if len(BASELINE_COLUMNS) == 1:
        pytest.skip("one table: nothing can be partly there")
    Base.metadata.tables[sorted(BASELINE_COLUMNS)[0]].create(sqlite_engine)
    with pytest.raises(SystemExit, match="only some of the tables"):
        migrate(sqlite_engine)


def point_service_at(monkeypatch, url):
    from app import database as db_module
    from app.config import settings
    monkeypatch.setattr(settings, "database_url", url)
    monkeypatch.setattr(db_module, "_engine", None)
    monkeypatch.setattr(db_module, "_SessionLocal", None)


def test_the_migrate_command_sets_up_the_services_own_sqlite_database(tmp_path, monkeypatch):
    """`python -m app.migrate` with the service's own engine set-up (the standalone compose path)."""
    url = f"sqlite:///{tmp_path / 'service.db'}"
    monkeypatch.setattr(sys, "argv", ["app.migrate"])
    point_service_at(monkeypatch, url)
    from app.migrate import main
    main()
    engine = create_engine(url)
    with engine.connect() as conn:
        assert version(conn) == BASELINE
        assert model_diffs(conn) == []
    engine.dispose()


# ---------------------------------------------------------------- Postgres

PG_URL = os.environ.get("TEST_POSTGRES_URL")
pg = pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")


@pytest.fixture
def new_pg_db():
    """Makes empty databases on the TEST_POSTGRES_URL server; drops them afterwards."""
    admin = create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    made = []

    def make():
        name = f"migrate_test_{uuid.uuid4().hex[:12]}"
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
        engine = create_engine(make_url(PG_URL).set(database=name))
        made.append((name, engine))
        return engine

    yield make
    with admin.connect() as conn:
        for name, engine in made:
            engine.dispose()
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def pg_engine(new_pg_db):
    return new_pg_db()


def pg_schema(conn):
    """Everything that makes up the tables, ignoring column order (prod's columns are in the order
    they were added)."""
    q = lambda sql: sorted(tuple(r) for r in conn.execute(text(sql)).all())  # noqa: E731
    return {
        "columns": q("SELECT table_name, column_name, data_type, character_maximum_length, is_nullable, "
                     "coalesce(column_default, '') FROM information_schema.columns "
                     "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"),
        "constraints": q("SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
                         "WHERE connamespace = 'public'::regnamespace AND conrelid::regclass::text <> 'alembic_version'"),
        "indexes": q("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
                     "AND tablename <> 'alembic_version'"),
        "sequences": q("SELECT sequencename, data_type FROM pg_sequences WHERE schemaname = 'public'"),
    }


def load_prod_schema(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql(PROD_SCHEMA.read_text())
        conn.exec_driver_sql("SET search_path TO public")


@pg
def test_new_postgres_database_matches_prod_and_the_models(pg_engine, new_pg_db):
    migrate(pg_engine)
    with pg_engine.connect() as conn:
        assert version(conn) == BASELINE
        assert model_diffs(conn) == []
        migrated = pg_schema(conn)
    prod = new_pg_db()
    load_prod_schema(prod)
    with prod.connect() as conn:
        assert pg_schema(conn) == migrated


@pg
def test_prods_tables_are_stamped_unchanged_and_keep_their_rows(pg_engine):
    load_prod_schema(pg_engine)
    with pg_engine.begin() as conn:
        insert_rows(conn)
        before = pg_schema(conn), row_counts(conn)
    migrate(pg_engine)
    migrate(pg_engine)  # and again: nothing to do
    with pg_engine.connect() as conn:
        assert version(conn) == BASELINE
        assert (pg_schema(conn), row_counts(conn)) == before
        assert model_diffs(conn) == []
