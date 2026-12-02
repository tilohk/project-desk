"""llm runs and change summaries

Revision ID: 6494bf119fa8
Revises: e677631999c2
Create Date: 2026-12-01 20:54:35.510487
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import project_desk.db.types

revision: str = "6494bf119fa8"
down_revision: str | None = "e677631999c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("feature", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("served_model", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=False),
        sa.Column("output_text", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "ok",
                "failed_check",
                "refusal",
                "truncated",
                "error",
                name="llmrunstatus",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("check_failures", sa.JSON(), nullable=False),
        sa.Column("stop_reason", sa.String(length=32), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Double(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", project_desk.db.types.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_runs")),
    )
    with op.batch_alter_table("llm_runs", schema=None) as batch_op:
        batch_op.create_index("ix_llm_runs_created", ["created_at"], unique=False)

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


def downgrade() -> None:
    with op.batch_alter_table("change_summaries", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_change_summaries_version_id"))

    op.drop_table("change_summaries")
    with op.batch_alter_table("llm_runs", schema=None) as batch_op:
        batch_op.drop_index("ix_llm_runs_created")

    op.drop_table("llm_runs")
