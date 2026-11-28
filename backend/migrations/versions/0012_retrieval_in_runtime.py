"""retrieval in runtime

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-28

Additive. The agent setting for answering from general knowledge (off for every existing
version), the sources an answer cites, and the count of citations removed from an answer.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_versions",
        sa.Column("general_answers", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column("executions", sa.Column("citations_dropped", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "citations_dropped_not_negative", "executions", "citations_dropped >= 0"
    )
    op.create_unique_constraint(
        "uq_knowledge_sources_id_agent_id", "knowledge_sources", ["id", "agent_id"]
    )
    op.create_table(
        "message_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("message_sequence", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("chunk_sequence", sa.Integer(), nullable=False),
        sa.CheckConstraint("page IS NULL OR page >= 1", name="page_positive"),
        sa.CheckConstraint("position >= 0", name="position_not_negative"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "agent_id"],
            ["conversations.id", "conversations.agent_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id", "message_sequence"],
            ["messages.conversation_id", "messages.sequence"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id", "agent_id"],
            ["knowledge_sources.id", "knowledge_sources.agent_id"],
            ondelete="SET NULL (source_id)",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conversation_id", "message_sequence", "position"),
    )
    op.create_index("ix_message_sources_source_id", "message_sources", ["source_id"])


def downgrade() -> None:
    op.drop_index("ix_message_sources_source_id", table_name="message_sources")
    op.drop_table("message_sources")
    op.drop_constraint("uq_knowledge_sources_id_agent_id", "knowledge_sources", type_="unique")
    op.drop_constraint("citations_dropped_not_negative", "executions", type_="check")
    op.drop_column("executions", "citations_dropped")
    op.drop_column("agent_versions", "general_answers")
