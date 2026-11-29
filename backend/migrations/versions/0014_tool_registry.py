"""tool registry

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-29

Additive. The tools each agent version enabled (none by default), and a record of every tool call
a model asked for, without its arguments or results. Records go with their execution (ADR-0005).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_versions",
        sa.Column("tools", sa.ARRAY(sa.String(length=64)), server_default="{}", nullable=False),
    )
    op.create_check_constraint("tools_ceiling", "agent_versions", "cardinality(tools) <= 10")
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("argument_bytes", sa.Integer(), nullable=False),
        sa.Column("argument_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'refused', 'failed', 'timed_out', 'cancelled')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "(status = 'succeeded') = (error_code IS NULL)", name="error_unless_succeeded"
        ),
        sa.CheckConstraint("duration_ms >= 0", name="duration_not_negative"),
        sa.CheckConstraint("argument_bytes >= 0", name="argument_bytes_not_negative"),
        sa.CheckConstraint("argument_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_hex"),
        sa.ForeignKeyConstraint(["execution_id"], ["executions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tool_calls_execution_id", "tool_calls", ["execution_id"])
    op.create_index(
        "ix_tool_calls_conversation_id_created_at",
        "tool_calls",
        ["conversation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_tool_calls_conversation_id_created_at", table_name="tool_calls")
    op.drop_index("ix_tool_calls_execution_id", table_name="tool_calls")
    op.drop_table("tool_calls")
    op.drop_constraint("tools_ceiling", "agent_versions", type_="check")
    op.drop_column("agent_versions", "tools")
