"""Baseline: imgcache's tables as its old startup code made them (prod and dev, 2026-12-11).

app.migrate stamps a database from before the migrations at this revision instead of running it.

Revision ID: 0001
Revises:
Create Date: 2026-12-11 01:32:36.812799
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('image_entries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('bucket', sa.String(), nullable=False),
    sa.Column('prefix', sa.String(), nullable=True),
    sa.Column('url', sa.String(), nullable=True),
    sa.Column('hash', sa.String(length=64), nullable=True),
    sa.Column('mime_type', sa.String(), nullable=True),
    sa.Column('size_bytes', sa.Integer(), nullable=True),
    sa.Column('filename', sa.String(), nullable=True),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('perceptual_hash', sa.String(length=16), nullable=True),
    sa.Column('file_extension', sa.String(length=10), nullable=True),
    sa.Column('client_name', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('meta_json', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('bucket', 'hash')
    )
    with op.batch_alter_table('image_entries', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_image_entries_hash'), ['hash'], unique=False)
        batch_op.create_index(batch_op.f('ix_image_entries_id'), ['id'], unique=False)
        batch_op.create_index(batch_op.f('ix_image_entries_url'), ['url'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('image_entries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_image_entries_url'))
        batch_op.drop_index(batch_op.f('ix_image_entries_id'))
        batch_op.drop_index(batch_op.f('ix_image_entries_hash'))

    op.drop_table('image_entries')
