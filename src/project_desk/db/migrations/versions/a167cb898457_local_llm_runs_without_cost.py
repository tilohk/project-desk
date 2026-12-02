"""local llm runs without cost

Revision ID: a167cb898457
Revises: 6494bf119fa8
Create Date: 2026-12-01 22:31:07.302018
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a167cb898457"
down_revision: str | None = "6494bf119fa8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("llm_runs", schema=None) as batch_op:
        batch_op.drop_column("cache_write_tokens")
        batch_op.drop_column("request_id")
        batch_op.drop_column("cost_usd")
        batch_op.drop_column("cache_read_tokens")
        batch_op.drop_column("served_model")


def downgrade() -> None:
    with op.batch_alter_table("llm_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("served_model", sa.VARCHAR(length=64), nullable=False))
        batch_op.add_column(sa.Column("cache_read_tokens", sa.INTEGER(), nullable=False))
        batch_op.add_column(sa.Column("cost_usd", sa.DOUBLE(), nullable=True))
        batch_op.add_column(sa.Column("request_id", sa.VARCHAR(length=64), nullable=True))
        batch_op.add_column(sa.Column("cache_write_tokens", sa.INTEGER(), nullable=False))
