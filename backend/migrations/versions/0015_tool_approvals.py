"""tool approvals

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-29

Additive. An answer can wait for the person to approve a sensitive tool (`waiting_approval`,
with what it needs to go on in `paused`), and each such call gets a `tool_approvals` row that goes
with its execution (ADR-0005).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "'running', 'succeeded', 'failed', 'cancelled', 'timed_out'"
NEW_STATUSES = OLD_STATUSES + ", 'waiting_approval'"


def upgrade() -> None:
    op.add_column("executions", sa.Column("paused", postgresql.JSONB(), nullable=True))
    op.drop_constraint("status_valid", "executions", type_="check")
    op.create_check_constraint("status_valid", "executions", f"status IN ({NEW_STATUSES})")
    op.drop_constraint("finished_unless_running", "executions", type_="check")
    op.create_check_constraint(
        "finished_unless_running",
        "executions",
        "(status IN ('running', 'waiting_approval')) = (finished_at IS NULL)",
    )
    op.create_check_constraint(
        "paused_when_waiting",
        "executions",
        "(status = 'waiting_approval' AND paused IS NOT NULL) OR status = 'running' "
        "OR paused IS NULL",
    )
    op.create_index(
        "uq_executions_waiting",
        "executions",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'waiting_approval'"),
    )
    op.create_table(
        "tool_approvals",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("agent_version", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("arguments", postgresql.JSONB(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("argument_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'denied', 'expired')", name="status_valid"
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (arguments IS NOT NULL AND summary IS NOT NULL)",
            name="private_while_pending",
        ),
        sa.CheckConstraint(
            "(status IN ('approved', 'denied')) = (decided_at IS NOT NULL)",
            name="decided_when_decided",
        ),
        sa.CheckConstraint("argument_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_hex"),
        sa.ForeignKeyConstraint(["execution_id"], ["executions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tool_approvals_execution_id", "tool_approvals", ["execution_id"])
    op.create_index(
        "ix_tool_approvals_conversation_id_created_at",
        "tool_approvals",
        ["conversation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_tool_approvals_conversation_id_created_at", table_name="tool_approvals")
    op.drop_index("ix_tool_approvals_execution_id", table_name="tool_approvals")
    op.drop_table("tool_approvals")
    # Kept as given up, never deleted: the older schema has no waiting state.
    op.execute(
        "UPDATE executions SET status = 'failed', error_code = 'abandoned', paused = NULL, "
        "finished_at = now() WHERE status = 'waiting_approval'"
    )
    op.drop_index("uq_executions_waiting", table_name="executions")
    op.drop_constraint("paused_when_waiting", "executions", type_="check")
    op.drop_constraint("finished_unless_running", "executions", type_="check")
    op.create_check_constraint(
        "finished_unless_running", "executions", "(status = 'running') = (finished_at IS NULL)"
    )
    op.drop_constraint("status_valid", "executions", type_="check")
    op.create_check_constraint("status_valid", "executions", f"status IN ({OLD_STATUSES})")
    op.drop_column("executions", "paused")
