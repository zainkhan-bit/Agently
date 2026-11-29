"""Memory under /api/workspaces/{workspace_id}/agents/{agent_id}.

Every route works on the caller's own notes only. Saving from a message names the conversation in
the path, so the creator check covers it like every other conversation route.
"""

from fastapi import APIRouter, Depends, status

from app.core.config import get_settings
from app.modules.agents.dependencies import AgentInWorkspace
from app.modules.conversations.dependencies import OwnConversation, never_cached
from app.modules.identity.dependencies import Db
from app.modules.memory import service
from app.modules.memory.dependencies import OwnNote
from app.modules.memory.models import MemoryNote
from app.modules.memory.schemas import MemoryOut, NoteIn, NoteOut, RememberIn, SettingsIn
from app.modules.workspaces.dependencies import MemberContext

router = APIRouter(
    prefix="/workspaces/{workspace_id}/agents/{agent_id}",
    tags=["memory"],
    dependencies=[Depends(never_cached)],
)


def _note(note: MemoryNote) -> NoteOut:
    return NoteOut(
        id=note.id,
        text=note.text,
        from_conversation=note.source_conversation_id,
        from_sequence=note.source_sequence,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def _memory(db: Db, context: MemberContext, agent: AgentInWorkspace) -> MemoryOut:
    settings = get_settings()
    return MemoryOut(
        enabled=service.is_enabled(db, context, agent.id),
        max_notes=settings.memory_notes_per_agent,
        max_chars=settings.memory_note_max_chars,
        notes=[_note(note) for note in service.list_notes(db, context, agent.id)],
    )


@router.get("/memory")
def get_memory(agent: AgentInWorkspace, context: MemberContext, db: Db) -> MemoryOut:
    return _memory(db, context, agent)


@router.put("/memory/settings")
def set_memory(
    body: SettingsIn, agent: AgentInWorkspace, context: MemberContext, db: Db
) -> MemoryOut:
    service.set_enabled(db, context, agent.id, body.enabled)
    return _memory(db, context, agent)


@router.post("/memory/notes", status_code=status.HTTP_201_CREATED)
def create_note(body: NoteIn, agent: AgentInWorkspace, context: MemberContext, db: Db) -> NoteOut:
    return _note(service.create_note(db, context, agent.id, body.text))


@router.delete("/memory/notes", status_code=status.HTTP_204_NO_CONTENT)
def delete_all_notes(agent: AgentInWorkspace, context: MemberContext, db: Db) -> None:
    service.delete_all(db, context, agent.id)


@router.patch("/memory/notes/{note_id}")
def update_note(
    body: NoteIn, note: OwnNote, agent: AgentInWorkspace, context: MemberContext, db: Db
) -> NoteOut:
    return _note(service.update_note(db, context, agent.id, note.id, body.text))


@router.delete("/memory/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note: OwnNote, agent: AgentInWorkspace, context: MemberContext, db: Db) -> None:
    service.delete_note(db, context, agent.id, note.id)


@router.post("/conversations/{conversation_id}/remember", status_code=status.HTTP_201_CREATED)
def remember(
    body: RememberIn,
    conversation: OwnConversation,
    agent: AgentInWorkspace,
    context: MemberContext,
    db: Db,
) -> NoteOut:
    """Save a note from one of the caller's own messages in their own conversation."""
    source = (conversation.id, body.sequence)
    return _note(service.create_note(db, context, agent.id, body.text, source=source))
