"""Memory rules.

Notes are private to one person on one agent: every query here names the person, the agent and
the workspace. Only the person writes them, through these functions; nothing here takes text from
the model or from documents. Writes take the agent lock, as the runtime does before reading notes,
so a note deleted or switched off before a message is accepted is never in its prompt. Note text
is never logged and never part of an error.
"""

import uuid
from collections.abc import Sequence

from pydantic_core import PydanticCustomError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.text import check_text, is_blank
from app.modules.agents.service import lock_agent
from app.modules.conversations.models import USER, StoredMessage
from app.modules.memory.models import MemoryNote, MemorySetting
from app.modules.memory.secrets import find_secret
from app.modules.workspaces.service import WorkspaceContext

SECRET_NAMES = {
    "card": "a card number",
    "password": "a password or PIN",
    "api_key": "an API key or access token",
    "private_key": "a private key",
}


class MemoryOffError(ConflictError):
    code = "memory_off"
    message = "Memory is off for this agent. Turn it on to save notes."


class MemoryLimitError(ConflictError):
    code = "memory_limit"
    message = "You have as many notes as this agent allows. Delete one first."


class NoteTooLongError(AppError):
    status_code = 422
    code = "memory_note_too_long"
    message = "This note is too long."


class NoteInvalidError(AppError):
    status_code = 422
    code = "memory_note_invalid"
    message = "This note is empty or contains invalid characters."


class NoteSecretError(AppError):
    status_code = 422
    code = "memory_secret"
    message = "This note looks like it contains a secret, so it was not saved."


class SourceInvalidError(AppError):
    status_code = 422
    code = "memory_source_invalid"
    message = "Only your own messages can be saved as notes."


def is_enabled(db: Session, context: WorkspaceContext, agent_id: uuid.UUID) -> bool:
    enabled = db.scalar(
        select(MemorySetting.enabled).where(*_own(MemorySetting, context, agent_id))
    )
    return enabled is not False  # no row means on


def list_notes(db: Session, context: WorkspaceContext, agent_id: uuid.UUID) -> Sequence[MemoryNote]:
    return db.scalars(
        select(MemoryNote)
        .where(*_own(MemoryNote, context, agent_id))
        .order_by(MemoryNote.created_at, MemoryNote.id)
    ).all()


def notes_for_prompt(db: Session, context: WorkspaceContext, agent_id: uuid.UUID) -> list[str]:
    """What goes into this person's next message: nothing while memory is off.

    Call it with the agent locked, as accepting a message does.
    """
    if not is_enabled(db, context, agent_id):
        return []
    return [note.text for note in list_notes(db, context, agent_id)]


def set_enabled(db: Session, context: WorkspaceContext, agent_id: uuid.UUID, enabled: bool) -> None:
    lock_agent(db, context, agent_id)
    row = db.scalar(select(MemorySetting).where(*_own(MemorySetting, context, agent_id)))
    if row is None:
        row = MemorySetting(
            workspace_id=context.workspace.id, agent_id=agent_id, user_id=context.user_id
        )
        db.add(row)
    row.enabled = enabled
    row.updated_at = clock.now()
    db.commit()


def check_new_note(db: Session, context: WorkspaceContext, agent_id: uuid.UUID, text: str) -> None:
    """Raises what saving this note would raise now. Saves and locks nothing: saving checks
    everything again under the agent lock."""
    if not is_enabled(db, context, agent_id):
        raise MemoryOffError()
    _checked(text)
    count = db.scalar(
        select(func.count()).select_from(MemoryNote).where(*_own(MemoryNote, context, agent_id))
    )
    if (count or 0) >= get_settings().memory_notes_per_agent:
        raise MemoryLimitError()


def create_note(
    db: Session,
    context: WorkspaceContext,
    agent_id: uuid.UUID,
    text: str,
    *,
    source: tuple[uuid.UUID, int] | None = None,
) -> MemoryNote:
    """``source`` is a conversation the caller created (checked by the route) and a sequence."""
    lock_agent(db, context, agent_id)
    if not is_enabled(db, context, agent_id):
        raise MemoryOffError()
    text = _checked(text)
    if source is not None and not _is_own_message(db, agent_id, *source):
        raise SourceInvalidError()
    count = db.scalar(
        select(func.count()).select_from(MemoryNote).where(*_own(MemoryNote, context, agent_id))
    )
    limit = get_settings().memory_notes_per_agent
    if (count or 0) >= limit:
        raise MemoryLimitError(
            f"You have {limit} notes, the most this agent allows. Delete one first."
        )
    now = clock.now()
    note = MemoryNote(
        workspace_id=context.workspace.id,
        agent_id=agent_id,
        user_id=context.user_id,
        text=text,
        source_conversation_id=source[0] if source else None,
        source_sequence=source[1] if source else None,
        created_at=now,
        updated_at=now,
    )
    db.add(note)
    db.commit()
    return note


def update_note(
    db: Session, context: WorkspaceContext, agent_id: uuid.UUID, note_id: uuid.UUID, text: str
) -> MemoryNote:
    """Allowed while memory is off: people can always tidy what is stored about them."""
    lock_agent(db, context, agent_id)
    note = db.scalar(
        select(MemoryNote)
        .where(MemoryNote.id == note_id, *_own(MemoryNote, context, agent_id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if note is None:
        raise NotFoundError()
    note.text = _checked(text)
    note.updated_at = clock.now()
    db.commit()
    return note


def delete_note(
    db: Session, context: WorkspaceContext, agent_id: uuid.UUID, note_id: uuid.UUID
) -> None:
    lock_agent(db, context, agent_id)
    deleted = db.execute(
        delete(MemoryNote)
        .where(MemoryNote.id == note_id, *_own(MemoryNote, context, agent_id))
        .execution_options(synchronize_session=False)
    )
    if deleted.rowcount == 0:
        raise NotFoundError()
    db.commit()


def delete_all(db: Session, context: WorkspaceContext, agent_id: uuid.UUID) -> None:
    lock_agent(db, context, agent_id)
    db.execute(
        delete(MemoryNote)
        .where(*_own(MemoryNote, context, agent_id))
        .execution_options(synchronize_session=False)
    )
    db.commit()


def delete_notes_from(
    db: Session, context: WorkspaceContext, agent_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """The caller's notes saved from this conversation. Does not commit; lock the agent first."""
    db.execute(
        delete(MemoryNote)
        .where(
            MemoryNote.source_conversation_id == conversation_id,
            *_own(MemoryNote, context, agent_id),
        )
        .execution_options(synchronize_session=False)
    )


def _is_own_message(
    db: Session, agent_id: uuid.UUID, conversation_id: uuid.UUID, sequence: int
) -> bool:
    """A message the person wrote: the route already checked that they created the conversation."""
    return (
        db.scalar(
            select(StoredMessage.id).where(
                StoredMessage.conversation_id == conversation_id,
                StoredMessage.agent_id == agent_id,
                StoredMessage.sequence == sequence,
                StoredMessage.role == USER,
            )
        )
        is not None
    )


def _checked(text: str) -> str:
    """The text as stored, or an error that never repeats it."""
    text = text.strip()
    maximum = get_settings().memory_note_max_chars
    if len(text) > maximum:
        raise NoteTooLongError(f"A note can have at most {maximum} characters.")
    try:
        valid = not is_blank(check_text(text, maximum))
    except PydanticCustomError:
        valid = False
    if not valid:
        raise NoteInvalidError()
    kind = find_secret(text)
    if kind is not None:
        raise NoteSecretError(
            f"This looks like {SECRET_NAMES[kind]}. Notes are sent to the AI provider with every "
            "message, so passwords, card numbers, keys and other secrets cannot be saved.",
            details={"kind": kind},
        )
    return text


def _own(model, context: WorkspaceContext, agent_id: uuid.UUID):
    return (
        model.workspace_id == context.workspace.id,
        model.agent_id == agent_id,
        model.user_id == context.user_id,
    )
