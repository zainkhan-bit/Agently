"""usage records

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-30

Additive. One row per model call, with no content. Every link is ON DELETE SET NULL and the
workspace and person are also kept as plain copies, so rows outlive what they describe
(ADR-0005 decision 3).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Checked at commit. One delete can reach a row through two links (an agent and its executions):
# a row written earlier in the same transaction is then checked once a SET NULL has updated it,
# which an immediate check would refuse while the other target is still being deleted.
LATE = {"deferrable": True, "initially": "DEFERRED"}


def upgrade() -> None:
    op.create_table(
        "usage_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("workspace_ref", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("user_ref", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=True),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("spend_id", sa.Uuid(), nullable=True),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("cost_nano_usd", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('builder', 'chat', 'tool_followup', 'approval_continue')",
            name="purpose_valid",
        ),
        sa.CheckConstraint(
            "status IN ('succeeded', 'failed', 'cancelled', 'timed_out')", name="status_valid"
        ),
        sa.CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_not_negative"),
        sa.CheckConstraint("cost_nano_usd >= 0", name="cost_not_negative"),
        sa.CheckConstraint(
            "(input_tokens IS NULL) = (output_tokens IS NULL)", name="tokens_known_together"
        ),
        sa.CheckConstraint(
            "(cost_nano_usd IS NULL) = (input_tokens IS NULL)", name="cost_from_tokens"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="SET NULL", **LATE),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL", **LATE),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="SET NULL", **LATE),
        sa.ForeignKeyConstraint(["execution_id"], ["executions.id"], ondelete="SET NULL", **LATE),
        sa.ForeignKeyConstraint(["spend_id"], ["provider_spend.id"], ondelete="SET NULL", **LATE),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("spend_id"),
    )
    op.create_index(
        "ix_usage_records_workspace_id_created_at", "usage_records", ["workspace_id", "created_at"]
    )
    op.create_index(
        "ix_usage_records_user_ref_created_at", "usage_records", ["user_ref", "created_at"]
    )
    op.create_index("ix_usage_records_agent_id", "usage_records", ["agent_id"])
    op.create_index("ix_usage_records_execution_id", "usage_records", ["execution_id"])


def downgrade() -> None:
    op.drop_table("usage_records")
