"""The only way for a request to reach a note: as the person who keeps it."""

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy import select

from app.core.errors import NotFoundError
from app.modules.agents.dependencies import AgentInWorkspace
from app.modules.identity.dependencies import Db
from app.modules.memory.models import MemoryNote
from app.modules.workspaces.dependencies import MemberContext


def get_note(
    note_id: uuid.UUID, agent: AgentInWorkspace, context: MemberContext, db: Db
) -> MemoryNote:
    """404 unless the caller keeps it for the agent in the path, whatever their role.

    Every route with ``note_id`` in its path must depend on this;
    tests/test_tenant_isolation.py enforces it.
    """
    note = db.scalar(
        select(MemoryNote).where(
            MemoryNote.id == note_id,
            MemoryNote.agent_id == agent.id,
            MemoryNote.workspace_id == context.workspace.id,
            MemoryNote.user_id == context.user_id,
        )
    )
    if note is None:
        raise NotFoundError()
    return note


OwnNote = Annotated[MemoryNote, Depends(get_note)]
