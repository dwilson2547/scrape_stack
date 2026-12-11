"""Baseline: filecache's tables as its old startup code made them (prod and dev, 2026-12-11).

app.migrate stamps a database from before the migrations at this revision instead of running it.

Revision ID: 0001
Revises:
Create Date: 2026-12-11 01:32:37.783242
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('files',
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.Column('file_path', sa.Text(), nullable=False),
    sa.Column('bucket', sa.String(), nullable=False),
    sa.Column('prefix', sa.String(), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=True),
    sa.Column('mime_type', sa.String(), nullable=True),
    sa.Column('filename', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('meta_json', sa.Text(), nullable=True),
    sa.Column('client_name', sa.String(), nullable=True),
    sa.PrimaryKeyConstraint('hash')
    )
    op.create_table('url_map',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('url', sa.String(), nullable=False),
    sa.Column('hash', sa.String(length=64), nullable=False),
    sa.Column('seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['hash'], ['files.hash'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('url_map', schema=None) as batch_op:
        batch_op.create_index('idx_url_hash', ['hash'], unique=False)
        batch_op.create_index(batch_op.f('ix_url_map_url'), ['url'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('url_map', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_url_map_url'))
        batch_op.drop_index('idx_url_hash')

    op.drop_table('url_map')
    op.drop_table('files')
