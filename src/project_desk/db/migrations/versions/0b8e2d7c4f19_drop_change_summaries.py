"""drop change summaries

AI change summaries were removed (docs/adr/0008). llm_runs stays for later AI features.

Revision ID: 0b8e2d7c4f19
Revises: a167cb898457
Create Date: 2026-12-02 14:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import project_desk.db.types

revision: str = "0b8e2d7c4f19"
down_revision: str | None = "a167cb898457"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("change_summaries", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_change_summaries_version_id"))
    op.drop_table("change_summaries")


def downgrade() -> None:
    op.create_table(
        "change_summaries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("previous_version_id", sa.Integer(), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("headline", sa.Text(), nullable=False),
        sa.Column("points", sa.JSON(), nullable=False),
        sa.Column("llm_run_id", sa.Integer(), nullable=True),
        sa.Column("created_at", project_desk.db.types.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["llm_run_id"],
            ["llm_runs.id"],
            name=op.f("fk_change_summaries_llm_run_id_llm_runs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["previous_version_id"],
            ["project_versions.id"],
            name=op.f("fk_change_summaries_previous_version_id_project_versions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["project_versions.id"],
            name=op.f("fk_change_summaries_version_id_project_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_summaries")),
        sa.UniqueConstraint(
            "version_id",
            "previous_version_id",
            "prompt_version",
            "model",
            name=op.f("uq_change_summaries_version_id_previous_version_id_prompt_version_model"),
        ),
    )
    with op.batch_alter_table("change_summaries", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_change_summaries_version_id"), ["version_id"], unique=False
        )
