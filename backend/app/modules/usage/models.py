"""The usage ledger: one row per model call the server sent, or may have sent. Holds no content.

Rows outlive what they describe (ADR-0005 decision 3): every link is ``ON DELETE SET NULL``, and
``workspace_ref`` and ``user_ref`` are plain copies that are never cleared, for billing and audit.
No conversation is named: which conversations a person has is private.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.model_mixins import UUIDPrimaryKeyMixin

BUILDER, CHAT, TOOL_FOLLOWUP, APPROVAL_CONTINUE = (
    "builder",
    "chat",
    "tool_followup",
    "approval_continue",
)
PURPOSES = (BUILDER, CHAT, TOOL_FOLLOWUP, APPROVAL_CONTINUE)
SUCCEEDED, FAILED, CANCELLED, TIMED_OUT = "succeeded", "failed", "cancelled", "timed_out"
STATUSES = (SUCCEEDED, FAILED, CANCELLED, TIMED_OUT)


# Checked at commit. One delete can reach a row through two links (an agent and its executions):
# a row written earlier in the same transaction is then checked once a SET NULL has updated it,
# which an immediate check would refuse while the other target is still being deleted.
_LATE = {"deferrable": True, "initially": "DEFERRED"}


def _among(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class UsageRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        CheckConstraint(_among("purpose", PURPOSES), name="purpose_valid"),
        CheckConstraint(_among("status", STATUSES), name="status_valid"),
        CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens_not_negative"),
        CheckConstraint("cost_nano_usd >= 0", name="cost_not_negative"),
        # Tokens are known together or not at all, and a cost only comes from known tokens.
        CheckConstraint(
            "(input_tokens IS NULL) = (output_tokens IS NULL)", name="tokens_known_together"
        ),
        CheckConstraint(
            "(cost_nano_usd IS NULL) = (input_tokens IS NULL)", name="cost_from_tokens"
        ),
        Index("ix_usage_records_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_usage_records_user_ref_created_at", "user_ref", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="SET NULL", **_LATE)
    )
    workspace_ref: Mapped[uuid.UUID] = mapped_column(nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", **_LATE)
    )
    user_ref: Mapped[uuid.UUID] = mapped_column(nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL", **_LATE), index=True
    )
    execution_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("executions.id", ondelete="SET NULL", **_LATE), index=True
    )
    # The spending row of a real call that succeeded: the same call, the same cost.
    spend_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("provider_spend.id", ondelete="SET NULL", **_LATE), unique=True
    )
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Empty = the provider did not say (the call failed, stopped or timed out). Never guessed.
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    # An estimate from the server's price table, in nano-dollars. Empty when tokens are.
    cost_nano_usd: Mapped[int | None] = mapped_column(BigInteger)
    # Set from app.core.clock, like provider_spend, so that months share one time source.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
