"""Activity and execution history: each person sees their own runs, owners see workspace counts.

A run is one execution: one attempt to answer one message. What is shown is metadata only: the
agent, when, how it ended, how long it took, which tools it used and what its model calls cost.
Never what anyone wrote. A person's runs are as private as their conversations (ADR-0005
decision 4): nobody else sees them, owners included. Owners see only counts for the workspace.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.agents.models import AgentVersion
from app.modules.conversations.models import Conversation
from app.modules.runtime.models import STATUSES, Execution
from app.modules.tools.models import ToolCallRecord
from app.modules.usage.models import UsageRecord
from app.modules.usage.service import month_bounds
from app.modules.workspaces.service import WorkspaceContext

PAGE_SIZE = 25


class UnknownCursorError(AppError):
    status_code = 422
    code = "unknown_cursor"
    message = "This page no longer exists. Start again from the newest runs."


@dataclass
class Run:
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    agent_version: int
    status: str
    error_code: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    tools_used: list[str] = field(default_factory=list)
    model_calls: int = 0
    cost_nano_usd: int | None = 0  # None when a call's cost is unknown


def own_runs(
    db: Session, context: WorkspaceContext, before: uuid.UUID | None, limit: int = PAGE_SIZE
) -> tuple[list[Run], uuid.UUID | None]:
    """The caller's own runs in this workspace, newest first, a page at a time."""
    mine = [
        Conversation.workspace_id == context.workspace.id,
        Conversation.user_id == context.user_id,
    ]
    query = (
        select(Execution, AgentVersion.name)
        .join(Conversation, Conversation.id == Execution.conversation_id)
        # The name of the version that made the run, as the run shows that version.
        .join(
            AgentVersion,
            (AgentVersion.agent_id == Execution.agent_id)
            & (AgentVersion.number == Execution.agent_version),
        )
        .where(*mine)
    )
    if before is not None:
        anchor = db.execute(
            select(Execution.started_at, Execution.id)
            .join(Conversation, Conversation.id == Execution.conversation_id)
            .where(Execution.id == before, *mine)
        ).one_or_none()
        if anchor is None:
            raise UnknownCursorError()
        query = query.where(tuple_(Execution.started_at, Execution.id) < tuple_(*anchor))
    rows = db.execute(
        query.order_by(Execution.started_at.desc(), Execution.id.desc()).limit(limit + 1)
    ).all()
    more = len(rows) > limit
    rows = rows[:limit]
    runs = [
        Run(
            id=execution.id,
            agent_id=execution.agent_id,
            agent_name=name,
            agent_version=execution.agent_version,
            status=execution.status,
            error_code=execution.error_code,
            started_at=execution.started_at,
            finished_at=execution.finished_at,
            duration_ms=execution.duration_ms,
        )
        for execution, name in rows
    ]
    by_id = {run.id: run for run in runs}
    if by_id:
        for execution_id, tool in db.execute(
            select(ToolCallRecord.execution_id, ToolCallRecord.tool_name)
            .where(
                ToolCallRecord.execution_id.in_(by_id),
                ToolCallRecord.status == "succeeded",
                ToolCallRecord.tool_name.is_not(None),
            )
            .group_by(ToolCallRecord.execution_id, ToolCallRecord.tool_name)
            .order_by(ToolCallRecord.tool_name)
        ):
            by_id[execution_id].tools_used.append(tool)
        for execution_id, calls, cost, unknown in db.execute(
            select(
                UsageRecord.execution_id,
                func.count(),
                func.coalesce(func.sum(UsageRecord.cost_nano_usd), 0),
                func.count().filter(UsageRecord.cost_nano_usd.is_(None)),
            )
            .where(UsageRecord.execution_id.in_(by_id))
            .group_by(UsageRecord.execution_id)
        ):
            run = by_id[execution_id]
            run.model_calls = calls
            run.cost_nano_usd = None if unknown else int(cost)
    return runs, (runs[-1].id if more else None)


@dataclass
class Counts:
    month: str
    runs: int
    by_status: dict[str, int]
    people: int  # how many members ran an agent this month
    agents: int  # how many agents were run


def workspace_counts(db: Session, context: WorkspaceContext, month: str | None) -> Counts:
    """Owners: how much the workspace's agents ran this month. Counts only, nobody's runs."""
    label, start, end = month_bounds(month)
    where = [
        Conversation.workspace_id == context.workspace.id,
        Execution.started_at >= start,
        Execution.started_at < end,
    ]
    base = select(Execution).join(Conversation, Conversation.id == Execution.conversation_id)
    statuses = dict.fromkeys(STATUSES, 0)
    for status, count in db.execute(
        base.with_only_columns(Execution.status, func.count())
        .where(*where)
        .group_by(Execution.status)
    ):
        statuses[status] = count
    people, agents = db.execute(
        base.with_only_columns(
            func.count(func.distinct(Conversation.user_id)),
            func.count(func.distinct(Execution.agent_id)),
        ).where(*where)
    ).one()
    return Counts(label, sum(statuses.values()), statuses, people, agents)
