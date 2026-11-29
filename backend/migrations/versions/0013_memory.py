"""memory

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-29

Additive. Notes one person keeps for one agent, and the per-person switch (no row means on).
Both go with the agent, the membership or the account, like conversations (ADR-0005).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _scope_keys() -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(
            ["agent_id", "workspace_id"],
            ["agents.id", "agents.workspace_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "workspace_id"],
            ["memberships.user_id", "memberships.workspace_id"],
            ondelete="CASCADE",
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "memory_notes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_conversation_id", sa.Uuid(), nullable=True),
        sa.Column("source_sequence", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("text <> ''", name="text_not_empty"),
        sa.CheckConstraint("char_length(text) <= 2000", name="text_ceiling"),
        sa.CheckConstraint(
            "(source_conversation_id IS NULL) = (source_sequence IS NULL)",
            name="source_complete",
        ),
        *_scope_keys(),
        sa.ForeignKeyConstraint(
            ["source_conversation_id", "source_sequence"],
            ["messages.conversation_id", "messages.sequence"],
            ondelete="SET NULL (source_conversation_id, source_sequence)",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_memory_notes_agent_id_user_id_created_at",
        "memory_notes",
        ["agent_id", "user_id", "created_at"],
    )
    op.create_index(
        "ix_memory_notes_user_id_workspace_id", "memory_notes", ["user_id", "workspace_id"]
    )
    op.create_index(
        "ix_memory_notes_source", "memory_notes", ["source_conversation_id", "source_sequence"]
    )
    op.create_table(
        "memory_settings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        *_scope_keys(),
        sa.PrimaryKeyConstraint("agent_id", "user_id"),
    )
    op.create_index(
        "ix_memory_settings_user_id_workspace_id", "memory_settings", ["user_id", "workspace_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_memory_settings_user_id_workspace_id", table_name="memory_settings")
    op.drop_table("memory_settings")
    op.drop_index("ix_memory_notes_source", table_name="memory_notes")
    op.drop_index("ix_memory_notes_user_id_workspace_id", table_name="memory_notes")
    op.drop_index("ix_memory_notes_agent_id_user_id_created_at", table_name="memory_notes")
    op.drop_table("memory_notes")
