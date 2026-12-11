"""One definition of every column, whichever program created the tables.

Before the migrations, two programs created these tables and whichever ran first won: the gRPC server's
schema.sql (prod: BIGINT ids, TEXT, REAL multipliers, nullable timestamps, is_overridden INTEGER) or this
API's create_all (dev: INTEGER ids, VARCHAR, DOUBLE PRECISION, NOT NULL timestamps, is_overridden BOOLEAN
with no default). Every statement here works on either shape and leaves both the same:
BIGINT ids and foreign key, TEXT, DOUBLE PRECISION multipliers, NOT NULL timestamps defaulting to now(),
and is_overridden BOOLEAN NOT NULL DEFAULT false.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMPED = {
    "buckets": ("created_at", "updated_at"),
    "domains": ("created_at", "updated_at"),
    "robots_txt_cache": ("created_at", "updated_at"),
    "global_config": ("updated_at",),
}


def upgrade() -> None:
    # 64-bit ids (BIGSERIAL in schema.sql, SERIAL from create_all) and the foreign key that points at one.
    for table in ("buckets", "domains", "robots_txt_cache"):
        op.execute(f"ALTER SEQUENCE {table}_id_seq AS bigint")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id TYPE bigint")
    op.execute("ALTER TABLE domains ALTER COLUMN bucket_id TYPE bigint")

    # TEXT rather than VARCHAR (no length limit either way).
    op.execute("ALTER TABLE buckets ALTER COLUMN name TYPE text")
    op.execute("ALTER TABLE domains ALTER COLUMN name TYPE text")
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN domain TYPE text, ALTER COLUMN raw_content TYPE text")
    op.execute("ALTER TABLE global_config ALTER COLUMN key TYPE text, ALTER COLUMN value TYPE text")

    # DOUBLE PRECISION: a REAL 1.1 reads back as 1.100000023841858. Going through numeric keeps the
    # value as written (REAL to numeric rounds to the 6 digits REAL holds).
    for table in ("buckets", "domains"):
        op.execute(f"ALTER TABLE {table} ALTER COLUMN backoff_multiplier TYPE double precision "
                   "USING backoff_multiplier::numeric::double precision")

    # Timestamps always set: fill any gap, then NOT NULL with now() as the default.
    for table, columns in TIMESTAMPED.items():
        op.execute(f"UPDATE {table} SET " + ", ".join(f"{c} = COALESCE({c}, now())" for c in columns)
                   + " WHERE " + " OR ".join(f"{c} IS NULL" for c in columns))
        op.execute(f"ALTER TABLE {table} " + ", ".join(
            f"ALTER COLUMN {c} SET DEFAULT now(), ALTER COLUMN {c} SET NOT NULL" for c in columns))

    # is_overridden: BOOLEAN NOT NULL DEFAULT false. The INTEGER default (0) has to go before the type
    # can change; ::int <> 0 reads both INTEGER (0/1) and BOOLEAN.
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden DROP DEFAULT")
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden TYPE boolean "
               "USING (is_overridden::int <> 0)")
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden SET DEFAULT false, "
               "ALTER COLUMN is_overridden SET NOT NULL")


def downgrade() -> None:
    # Back to schema.sql's shape (0001). Ids stay BIGINT: that is what schema.sql had too.
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden DROP DEFAULT")
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden TYPE integer "
               "USING (CASE WHEN is_overridden THEN 1 ELSE 0 END)")
    op.execute("ALTER TABLE robots_txt_cache ALTER COLUMN is_overridden SET DEFAULT 0")
    for table, columns in TIMESTAMPED.items():
        op.execute(f"ALTER TABLE {table} " + ", ".join(
            f"ALTER COLUMN {c} DROP NOT NULL, ALTER COLUMN {c} SET DEFAULT CURRENT_TIMESTAMP" for c in columns))
    for table in ("buckets", "domains"):
        op.execute(f"ALTER TABLE {table} ALTER COLUMN backoff_multiplier TYPE real")
    op.execute("ALTER TABLE domains ALTER COLUMN bucket_id TYPE integer")
