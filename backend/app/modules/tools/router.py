"""The tools a member can enable, under /api/workspaces/{workspace_id}/tools.

A workspace route, so that only members see it and the isolation matrix covers it. The list comes
from the server's registry; nothing here can change it.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.tools.registry import get_registry
from app.modules.workspaces.dependencies import MemberContext

router = APIRouter(prefix="/workspaces/{workspace_id}/tools", tags=["tools"])


class ToolOut(BaseModel):
    name: str
    description: str
    risk: Literal["low", "sensitive"]  # sensitive tools need approval and cannot be enabled yet


class ToolList(BaseModel):
    items: list[ToolOut]


@router.get("")
def list_tools(context: MemberContext) -> ToolList:
    tools = sorted(get_registry().values(), key=lambda tool: tool.name)
    return ToolList(
        items=[ToolOut(name=t.name, description=t.description, risk=t.risk) for t in tools]
    )
