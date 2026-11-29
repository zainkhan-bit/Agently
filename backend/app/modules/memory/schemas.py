"""Request and response shapes for memory. Nothing about other people."""

import uuid

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.modules.agents.schemas import UtcDatetime

# Bounds the body only; the configured cap and its error come from the service.
TEXT_INPUT_MAX = 10_000


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=TEXT_INPUT_MAX, repr=False)


class RememberIn(NoteIn):
    """A note from one of the person's own messages, edited or not, in the conversation path."""

    sequence: int = Field(ge=1, le=1_000_000)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool


class NoteOut(BaseModel):
    id: uuid.UUID
    text: str = Field(repr=False)
    # The conversation and message it was saved from; both empty once that conversation is
    # deleted or when it was typed in the Memory tab. Not named conversation_id: requests name
    # conversations in the path only.
    from_conversation: uuid.UUID | None
    from_sequence: int | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class MemoryOut(BaseModel):
    enabled: bool
    max_notes: int
    max_chars: int
    notes: list[NoteOut]  # oldest first
