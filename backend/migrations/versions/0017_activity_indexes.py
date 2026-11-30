"""activity indexes

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-30

Additive. Indexes for the activity history: a workspace's conversations (owners' counts) and a
conversation's runs by start time (each person's runs, newest first).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_conversations_workspace_id", "conversations", ["workspace_id"])
    op.create_index(
        "ix_executions_conversation_id_started_at", "executions", ["conversation_id", "started_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_executions_conversation_id_started_at", table_name="executions")
    op.drop_index("ix_conversations_workspace_id", table_name="conversations")
