"""What a workspace used, under /api/workspaces/{workspace_id}/usage.

Owners see the workspace's totals, by agent and by member; members see only their own. Counts,
tokens and estimated costs only: never what anyone wrote, and no conversation.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.modules.identity.dependencies import Db
from app.modules.usage import service
from app.modules.workspaces.dependencies import MemberContext

router = APIRouter(prefix="/workspaces/{workspace_id}/usage", tags=["usage"])

# 2020 to 2099: anything else is a typo, not a month with usage.
MONTH = r"^20[2-9][0-9]-(0[1-9]|1[0-2])$"


class TotalsOut(BaseModel):
    calls: int
    input_tokens: int
    output_tokens: int
    cost_nano_usd: int  # an estimate from the server's price table
    unknown_calls: int  # calls whose tokens the provider did not report


class AgentUsageOut(BaseModel):
    kind: Literal["agent", "builder", "deleted"]
    agent_id: uuid.UUID | None
    name: str | None
    totals: TotalsOut


class MemberUsageOut(BaseModel):
    user_id: uuid.UUID | None  # None: people who are no longer members, together
    email: str | None
    totals: TotalsOut


class UsageOut(BaseModel):
    month: str
    scope: Literal["workspace", "own"]
    totals: TotalsOut
    by_agent: list[AgentUsageOut]
    by_member: list[MemberUsageOut] | None  # owners only


def _totals(value: service.Totals) -> TotalsOut:
    return TotalsOut(**vars(value))


@router.get("")
def get_usage(
    context: MemberContext,
    db: Db,
    month: Annotated[str | None, Query(pattern=MONTH)] = None,
) -> UsageOut:
    summary = service.summarize(db, context, month)
    return UsageOut(
        month=summary.month,
        scope=summary.scope,
        totals=_totals(summary.totals),
        by_agent=[
            AgentUsageOut(kind=kind, agent_id=agent_id, name=name, totals=_totals(value))
            for kind, agent_id, name, value in summary.by_agent
        ],
        by_member=(
            None
            if summary.by_member is None
            else [
                MemberUsageOut(user_id=user_id, email=email, totals=_totals(value))
                for user_id, email, value in summary.by_member
            ]
        ),
    )
