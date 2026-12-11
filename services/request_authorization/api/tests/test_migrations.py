"""The migrations against a real Postgres, from each starting point a database can be in:

- empty (a new install);
- made by the gRPC server's old schema.sql (prod's shape before the migrations);
- made by this API's old create_all (dev's shape: the same tables, other column types).

All three must end with exactly the same schema, matching app/models.py, with their rows intact.
Needs TEST_POSTGRES_URL: a Postgres where the tests may create and drop databases (CI starts one).
"""
import os
import uuid
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.database import Base
from app import models  # noqa: F401  (registers the tables)
from app.migrate import migrate

ADMIN_URL = os.environ.get("TEST_POSTGRES_URL")
FIXTURES = Path(__file__).parent / "fixtures"

pytestmark = pytest.mark.skipif(
    not ADMIN_URL, reason="set TEST_POSTGRES_URL to a Postgres the tests may create databases in")

SEEDED_KEYS = {
    "default_pool_size", "default_base_delay_ms", "default_backoff_multiplier", "default_max_delay_ms",
    "default_recovery_threshold", "robots_txt_ttl_hours", "robots_txt_retry_hours",
    "config_reload_interval_seconds",
}


@pytest.fixture
def new_db():
    """Makes empty databases (each call a new one) and drops them afterwards."""
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    made = []

    def make() -> str:
        name = f"ra_test_{uuid.uuid4().hex[:12]}"
        with admin.connect() as c:
            c.execute(text(f'CREATE DATABASE "{name}"'))
        made.append(name)
        return make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)

    yield make
    with admin.connect() as c:
        for name in made:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def db_url(new_db):
    return new_db()


def run_sql(url: str, sql: str) -> None:
    engine = create_engine(url)
    raw = engine.raw_connection()
    try:
        raw.cursor().execute(sql)
        raw.commit()
    finally:
        raw.close()
        engine.dispose()


def query(url: str, sql: str) -> list[tuple]:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            return [tuple(r) for r in c.execute(text(sql))]
    finally:
        engine.dispose()


def snapshot(url: str) -> dict:
    """Everything about the schema that should be identical however the database started."""
    return {
        "columns": query(url, """
            SELECT table_name, column_name, data_type, is_nullable, column_default
            FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2"""),
        "constraints": query(url, """
            SELECT conrelid::regclass::text, contype, pg_get_constraintdef(oid)
            FROM pg_constraint WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2, 3"""),
        "sequences": query(url, "SELECT sequencename, data_type::text FROM pg_sequences ORDER BY 1"),
        "version": query(url, "SELECT version_num FROM alembic_version"),
    }


def model_diffs(url: str) -> list:
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            ctx = MigrationContext.configure(c, opts={"compare_type": True})
            return [d for d in compare_metadata(ctx, Base.metadata)
                    if not (d[0] == "remove_table" and d[1].name == "alembic_version")]
    finally:
        engine.dispose()


@pytest.fixture
def fresh_snapshot(new_db):
    """The schema a new install ends up with (in a database of its own)."""
    url = new_db()
    migrate(url)
    return snapshot(url)


def test_new_database_matches_the_models(db_url):
    migrate(db_url)
    assert model_diffs(db_url) == []
    assert query(db_url, "SELECT version_num FROM alembic_version") == [("0002",)]
    assert {k for (k,) in query(db_url, "SELECT key FROM global_config")} == SEEDED_KEYS


def test_running_again_changes_nothing(db_url):
    migrate(db_url)
    before = snapshot(db_url)
    migrate(db_url)
    assert snapshot(db_url) == before


def test_server_shaped_database(db_url, fresh_snapshot):
    """Prod: tables from schema.sql, is_overridden INTEGER, REAL multipliers."""
    run_sql(db_url, (FIXTURES / "schema_from_server.sql").read_text())
    run_sql(db_url, """
        INSERT INTO buckets (name, backoff_multiplier) VALUES ('slow', 1.1);
        INSERT INTO domains (name, bucket_id) VALUES ('a.example', 1), ('b.example', NULL);
        INSERT INTO robots_txt_cache (domain, crawl_delay_ms, is_overridden, override_delay_ms)
            VALUES ('a.example', 10000, 1, 2000), ('b.example', NULL, 0, NULL);
        UPDATE global_config SET value = '7' WHERE key = 'default_pool_size';
    """)
    migrate(db_url)

    assert snapshot(db_url) == fresh_snapshot
    assert model_diffs(db_url) == []
    assert query(db_url, "SELECT domain, is_overridden, override_delay_ms FROM robots_txt_cache ORDER BY 1") == [
        ("a.example", True, 2000), ("b.example", False, None)]
    assert query(db_url, "SELECT name, backoff_multiplier FROM buckets") == [("slow", 1.1)]
    assert query(db_url, "SELECT d.name, b.name FROM domains d LEFT JOIN buckets b ON b.id = d.bucket_id ORDER BY 1") == [
        ("a.example", "slow"), ("b.example", None)]
    assert query(db_url, "SELECT value FROM global_config WHERE key = 'default_pool_size'") == [("7",)]


def test_api_shaped_database(db_url, fresh_snapshot):
    """Dev: tables from the API's create_all (pg_dump of dev, 2026-12-10), is_overridden BOOLEAN."""
    run_sql(db_url, (FIXTURES / "schema_from_api_create_all.sql").read_text())
    run_sql(db_url, """
        INSERT INTO domains (name) VALUES ('a.example');
        INSERT INTO robots_txt_cache (domain, crawl_delay_ms, is_overridden) VALUES ('a.example', 5000, true);
        INSERT INTO global_config (key, value) VALUES ('default_pool_size', '1');
    """)
    migrate(db_url)

    snap = snapshot(db_url)
    assert snap["columns"] == fresh_snapshot["columns"]
    assert snap["constraints"] == fresh_snapshot["constraints"]
    assert snap["sequences"] == fresh_snapshot["sequences"]
    assert model_diffs(db_url) == []
    assert query(db_url, "SELECT domain, is_overridden FROM robots_txt_cache") == [("a.example", True)]
    # Stamped, so 0001's seed did not run: rows that were there are all that is there.
    assert query(db_url, "SELECT key FROM global_config") == [("default_pool_size",)]


def test_some_tables_missing_is_refused(db_url):
    run_sql(db_url, "CREATE TABLE domains (id serial PRIMARY KEY, name text)")
    with pytest.raises(SystemExit, match="only some of the tables"):
        migrate(db_url)
    assert query(db_url, "SELECT count(*) FROM pg_tables WHERE tablename = 'alembic_version'") == [(0,)]


def test_downgrade_and_upgrade_again(db_url, fresh_snapshot):
    from alembic import command
    from alembic.config import Config
    from app.migrate import ALEMBIC_INI

    migrate(db_url)
    cfg = Config(str(ALEMBIC_INI))
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.downgrade(cfg, "0001")
            assert conn.execute(text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'robots_txt_cache' AND column_name = 'is_overridden'")).scalar() == "integer"
    finally:
        engine.dispose()
    migrate(db_url)
    assert snapshot(db_url) == fresh_snapshot
