"""save_memory_note: the only way the model can write memory, and only with approval (ADR-0008).

Sensitive: every call waits until the person who owns the conversation approves that exact note.
Saving goes through the memory service, so the secret check, the caps, memory on or off and the
lock order are the same as for a note the person types. A proposal that could not be saved is
refused at once, without asking. Errors are fixed texts; the note is never repeated in them.
"""

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.database import get_session_factory
from app.core.errors import AppError
from app.modules.tools.registry import SENSITIVE, ToolContext, ToolSpec
from app.modules.workspaces.models import Membership, Workspace
from app.modules.workspaces.service import WorkspaceContext

MAX_NOTE_CHARS = 2_000  # the database's ceiling; the configured cap is checked when saving


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(
        max_length=MAX_NOTE_CHARS,
        description="One short fact or preference about the person, in their words if possible.",
    )


def _new_session():
    """A session of its own: the tool runs on its own thread. Tests give it theirs."""
    return get_session_factory()()


def _memory():
    """Imported when used: the memory service needs the agents module, which needs this one."""
    from app.modules.memory import service

    return service


def _reason(error: AppError) -> str:
    memory = _memory()
    if isinstance(error, memory.MemoryOffError):
        return "Error: memory is off for this agent, so nothing can be saved"
    if isinstance(error, memory.MemoryLimitError):
        return "Error: the memory is full; the person must delete a note first"
    if isinstance(error, memory.NoteSecretError):
        return "Error: the note looks like a secret and cannot be saved"
    if isinstance(error, memory.NoteTooLongError | memory.NoteInvalidError):
        return "Error: the note is too long or empty"
    return "Error: the note could not be saved"


def _context(db, context: ToolContext) -> WorkspaceContext | None:
    """The person's membership now; None when it is gone."""
    workspace = db.get(Workspace, context.workspace_id)
    role = db.scalar(
        select(Membership.role).where(
            Membership.workspace_id == context.workspace_id,
            Membership.user_id == context.user_id,
        )
    )
    return WorkspaceContext(workspace, context.user_id, role) if workspace and role else None


def _precheck(context: ToolContext, arguments: Note) -> str | None:
    with _new_session() as db:
        member = _context(db, context)
        if member is None:
            return "Error: the note could not be saved"
        try:
            _memory().check_new_note(db, member, context.agent_id, arguments.text)
        except AppError as error:
            return _reason(error)
    return None


def _save(context: ToolContext, arguments: Note) -> str:
    with _new_session() as db:
        member = _context(db, context)
        if member is None:
            return "Error: the note could not be saved"
        if context.cancel.is_set():
            return "Error: the note could not be saved"
        try:
            _memory().create_note(db, member, context.agent_id, arguments.text)
        except AppError as error:
            db.rollback()
            return _reason(error)
    return "Saved the note in the person's memory for this agent."


SAVE_MEMORY_NOTE = ToolSpec(
    name="save_memory_note",
    description=(
        "Proposes a short note to keep in the person's memory for this agent, such as a "
        "preference. Use it only when the person asks you to remember something. The person "
        "must approve each note; it is saved only then."
    ),
    arguments=Note,
    risk=SENSITIVE,
    timeout_seconds=10,  # above the 5 s wait for the agent lock, so a save never outlives it
    max_output_chars=200,
    handler=_save,
    summary=lambda arguments: f"Save this note to your memory: {arguments.text}",
    precheck=_precheck,
)
