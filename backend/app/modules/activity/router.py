"""Activity history, under /api/workspaces/{workspace_id}/activity.

``GET /activity`` lists the caller's own runs, newest first, a page at a time: every member sees
only their own. ``GET /activity/summary`` gives owners the workspace's counts for a month, never
anyone's runs. No message text anywhere.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.modules.activity import service
from app.modules.identity.dependencies import Db
from app.modules.usage.router import MONTH
from app.modules.workspaces.dependencies import MemberContext, OwnerContext

router = APIRouter(prefix="/workspaces/{workspace_id}/activity", tags=["activity"])

Status = Literal["running", "succeeded", "failed", "cancelled", "timed_out", "waiting_approval"]


class RunOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    agent_version: int
    status: Status
    error_code: str | None  # one of the server's own codes, never provider text
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    tools_used: list[str]
    model_calls: int
    cost_nano_usd: int | None  # an estimate; None when a call's cost is unknown


class RunPage(BaseModel):
    items: list[RunOut]
    next_before: uuid.UUID | None


class CountsOut(BaseModel):
    month: str
    runs: int
    by_status: dict[Status, int]
    people: int
    agents: int


@router.get("")
def list_own_runs(context: MemberContext, db: Db, before: uuid.UUID | None = None) -> RunPage:
    """The newest page without ``before``; the one after it with the last ``next_before``."""
    runs, next_before = service.own_runs(db, context, before)
    return RunPage(items=[RunOut(**vars(run)) for run in runs], next_before=next_before)


@router.get("/summary")
def workspace_summary(
    context: OwnerContext,
    db: Db,
    month: Annotated[str | None, Query(pattern=MONTH)] = None,
) -> CountsOut:
    return CountsOut(**vars(service.workspace_counts(db, context, month)))
