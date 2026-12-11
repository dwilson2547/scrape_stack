"""Baseline: request_auth's tables as the gRPC server's schema.sql created them (prod, before 2026-12-11).

Databases from before the migrations are stamped at this revision without running it (app.migrate); a new
database runs it. 0002 then gives every database the same column types.

Revision ID: 0001
Revises:
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Verbatim from server/app/db/schema.sql as it stood when the migrations took over (the server applied
# it at every start until then), including the default settings it seeded.
SCHEMA = """
CREATE TABLE IF NOT EXISTS buckets (
    id                  BIGSERIAL PRIMARY KEY,
    name                TEXT    NOT NULL UNIQUE,
    pool_size           INTEGER,
    base_delay_ms       INTEGER,
    backoff_multiplier  REAL,
    max_delay_ms        INTEGER,
    recovery_threshold  INTEGER,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS domains (
    id                  BIGSERIAL PRIMARY KEY,
    name                TEXT    NOT NULL UNIQUE,
    bucket_id           INTEGER REFERENCES buckets(id) ON DELETE SET NULL,
    pool_size           INTEGER,
    base_delay_ms       INTEGER,
    backoff_multiplier  REAL,
    max_delay_ms        INTEGER,
    recovery_threshold  INTEGER,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS robots_txt_cache (
    id                      BIGSERIAL PRIMARY KEY,
    domain                  TEXT    NOT NULL UNIQUE,
    raw_content             TEXT,
    crawl_delay_ms          INTEGER,
    fetched_at              TIMESTAMP,
    expires_at              TIMESTAMP,
    checked_at              TIMESTAMP,
    is_overridden           INTEGER NOT NULL DEFAULT 0,
    override_delay_ms       INTEGER,
    original_crawl_delay_ms INTEGER,
    created_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS global_config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO global_config (key, value) VALUES
    ('default_pool_size',              '1'),
    ('default_base_delay_ms',          '5000'),
    ('default_backoff_multiplier',     '3.0'),
    ('default_max_delay_ms',           '60000'),
    ('default_recovery_threshold',     '10'),
    ('robots_txt_ttl_hours',           '24'),
    ('robots_txt_retry_hours',         '24'),
    ('config_reload_interval_seconds', '30')
ON CONFLICT (key) DO NOTHING;
"""


def upgrade() -> None:
    op.execute(SCHEMA)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS domains, buckets, robots_txt_cache, global_config")
