"""Response shapes for conversations. No provider data and nothing about other people."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.agents.schemas import UtcDatetime


class ConversationOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    message_count: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class ConversationPage(BaseModel):
    items: list[ConversationOut]
    total: int


class SourceOut(BaseModel):
    """A document an answer cites. Both empty when the document was deleted since."""

    name: str | None
    page: int | None


class MessageOut(BaseModel):
    id: uuid.UUID
    sequence: int
    role: Literal["user", "assistant"]
    content: str = Field(repr=False)
    agent_version: int | None
    request_id: uuid.UUID | None  # to repeat the request of a message that was never answered
    created_at: UtcDatetime
    sources: list[SourceOut] = []  # answers only: the documents it cites, first cited first
    tools_used: list[str] = []  # answers only: tools that gave a result, once each, in order


class MessagePage(BaseModel):
    items: list[MessageOut]  # in order
    next_before: int | None  # pass as `before` for the messages before these; None at the start
