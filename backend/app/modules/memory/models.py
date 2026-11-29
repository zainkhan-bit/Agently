"""Memory: short notes one person keeps for one agent, and whether that person uses them.

Private like conversations: only the person reads or changes them. Written only by the person,
never by the model or from documents. The text is never logged.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core import clock
from app.core.database import Base
from app.core.model_mixins import TimestampMixin, UUIDPrimaryKeyMixin

# A ceiling far above the configured cap, so lowering or raising the cap needs no migration.
NOTE_CEILING = 2_000


def _scope_keys() -> tuple[ForeignKeyConstraint, ForeignKeyConstraint]:
    """The agent is one of this workspace, and the person a member of it. Deleting the agent,
    the membership or the account (through its memberships) deletes the row (ADR-0005)."""
    return (
        ForeignKeyConstraint(
            ["agent_id", "workspace_id"],
            ["agents.id", "agents.workspace_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "workspace_id"],
            ["memberships.user_id", "memberships.workspace_id"],
            ondelete="CASCADE",
        ),
    )


class MemoryNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "memory_notes"
    __table_args__ = (
        *_scope_keys(),
        # The message it was saved from. Deleting the conversation keeps the note and empties
        # only the link. That the message is the person's own is checked by the service.
        ForeignKeyConstraint(
            ["source_conversation_id", "source_sequence"],
            ["messages.conversation_id", "messages.sequence"],
            ondelete="SET NULL (source_conversation_id, source_sequence)",
        ),
        CheckConstraint("text <> ''", name="text_not_empty"),
        CheckConstraint(f"char_length(text) <= {NOTE_CEILING}", name="text_ceiling"),
        CheckConstraint(
            "(source_conversation_id IS NULL) = (source_sequence IS NULL)",
            name="source_complete",
        ),
        Index("ix_memory_notes_agent_id_user_id_created_at", "agent_id", "user_id", "created_at"),
        Index("ix_memory_notes_user_id_workspace_id", "user_id", "workspace_id"),
        Index("ix_memory_notes_source", "source_conversation_id", "source_sequence"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source_conversation_id: Mapped[uuid.UUID | None] = mapped_column()
    source_sequence: Mapped[int | None] = mapped_column(Integer)


class MemorySetting(Base):
    """Only turning memory off writes a row: no row means on."""

    __tablename__ = "memory_settings"
    __table_args__ = (
        PrimaryKeyConstraint("agent_id", "user_id"),
        *_scope_keys(),
        Index("ix_memory_settings_user_id_workspace_id", "user_id", "workspace_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=lambda: clock.now(),
    )
