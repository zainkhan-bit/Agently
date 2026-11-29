"""A record of every tool call a model asked for, run or refused. Holds no arguments or results.

Goes with its execution, so with the conversation, the agent, the workspace and the person's
membership (ADR-0005).
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.model_mixins import UUIDPrimaryKeyMixin

SUCCEEDED, REFUSED, FAILED = "succeeded", "refused", "failed"
TIMED_OUT, CANCELLED = "timed_out", "cancelled"
# The only list of status values: the check constraint below is built from it.
STATUSES = (SUCCEEDED, REFUSED, FAILED, TIMED_OUT, CANCELLED)


class ToolCallRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({', '.join(repr(status) for status in STATUSES)})", name="status_valid"
        ),
        # A call that gave a result has no error, and every other one has its code.
        CheckConstraint(
            f"(status = '{SUCCEEDED}') = (error_code IS NULL)", name="error_unless_succeeded"
        ),
        CheckConstraint("duration_ms >= 0", name="duration_not_negative"),
        CheckConstraint("argument_bytes >= 0", name="argument_bytes_not_negative"),
        CheckConstraint("argument_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_hex"),
        Index("ix_tool_calls_conversation_id_created_at", "conversation_id", "created_at"),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Plain copies, for audit: the execution already ties them together.
    conversation_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False)
    # A registry name, or None when the model asked for a tool that does not exist: what it
    # wrote there is model text, like the arguments.
    tool_name: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(50))
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    argument_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    argument_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


PENDING, APPROVED, DENIED, EXPIRED = "pending", "approved", "denied", "expired"
APPROVAL_STATUSES = (PENDING, APPROVED, DENIED, EXPIRED)


class ToolApproval(UUIDPrimaryKeyMixin, Base):
    """A sensitive tool call waiting for, or decided by, the person who owns the conversation.

    Bound to the exact validated arguments: the call that runs is the one stored here, checked
    against its fingerprint. Arguments and summary are private and kept only while pending.
    """

    __tablename__ = "tool_approvals"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({', '.join(repr(status) for status in APPROVAL_STATUSES)})",
            name="status_valid",
        ),
        # Pending keeps what it needs to run; a decided one keeps only the record.
        CheckConstraint(
            f"(status = '{PENDING}') = (arguments IS NOT NULL AND summary IS NOT NULL)",
            name="private_while_pending",
        ),
        CheckConstraint(
            f"(status IN ('{APPROVED}', '{DENIED}')) = (decided_at IS NOT NULL)",
            name="decided_when_decided",
        ),
        CheckConstraint("argument_fingerprint ~ '^[0-9a-f]{64}$'", name="fingerprint_hex"),
        Index("ix_tool_approvals_conversation_id_created_at", "conversation_id", "created_at"),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("executions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_version: Mapped[int] = mapped_column(Integer, nullable=False)
    call_id: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    arguments: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    summary: Mapped[str | None] = mapped_column(Text)
    argument_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
