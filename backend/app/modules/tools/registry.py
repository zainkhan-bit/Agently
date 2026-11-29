"""The tools agents may use. They are defined here, in server code, and nowhere else.

Nothing at runtime adds, removes or changes a tool: not the model, people, documents, agent
configuration or generated drafts. An agent version only names the tools a member enabled, and the
model may only ask for one; what runs is decided by ``validation.check_call`` against this list.

Each tool's arguments are a Pydantic model that forbids unknown fields and converts nothing. The
schema the model sees is generated from that same model, so the two cannot disagree.

The built-in tools are in builtin.py. Tests replace the whole registry with their own.
"""

import re
import threading
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel

from app.core.config import get_settings
from app.modules.providers.contract import ToolDefinition

LOW = "low"
SENSITIVE = "sensitive"  # always needs a person's approval, which does not exist yet
Risk = Literal["low", "sensitive"]
NAME = re.compile(r"[a-z][a-z0-9_]{1,40}")
MAX_DESCRIPTION_CHARS = 500
# Up to the per-answer cap of results must fit the prompt's budget next to everything else.
MAX_OUTPUT_CHARS = 4_000


@dataclass(frozen=True)
class ToolContext:
    """Who a tool runs for. Always from the server's session, never from the model."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    agent_id: uuid.UUID
    agent_version: int
    conversation_id: uuid.UUID
    cancel: threading.Event  # set when the person stops or the time is up: end soon after
    deadline: float  # time.monotonic() by which the result must be back


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    arguments: type[BaseModel]
    risk: Risk
    timeout_seconds: float
    max_output_chars: int
    # Gets validated arguments only. Returns text for the model, which treats it as data.
    handler: Callable[[ToolContext, BaseModel], str] = field(repr=False)
    # Sensitive tools: what the person approves, in plain words (shown as text, never markup).
    summary: Callable[[BaseModel], str] | None = field(default=None, repr=False)
    # Sensitive tools: a reason the proposal cannot work, given to the model at once instead of
    # asking the person (for example memory being off). None when it may be asked.
    precheck: Callable[[ToolContext, BaseModel], str | None] | None = field(
        default=None, repr=False
    )

    def definition(self) -> ToolDefinition:
        return ToolDefinition(self.name, self.description, self.arguments.model_json_schema())


def get_registry() -> Mapping[str, ToolSpec]:
    return _TOOLS


def check_registry(tools: Mapping[str, ToolSpec]) -> None:
    """Refuse to start with a tool that breaks the rules every tool must keep."""
    timeout = get_settings().provider_timeout_seconds
    for key, tool in tools.items():
        config = tool.arguments.model_config
        problems = [
            (key != tool.name or not NAME.fullmatch(tool.name), "a name of a-z, 0-9 and _"),
            (not 0 < len(tool.description) <= MAX_DESCRIPTION_CHARS, "a short description"),
            (config.get("extra") != "forbid", "arguments that forbid unknown fields"),
            (config.get("strict") is not True, "strict arguments"),
            (tool.risk not in (LOW, SENSITIVE), "a known risk level"),
            (not 0 < tool.timeout_seconds <= timeout, "a timeout within the answer's deadline"),
            (not 0 < tool.max_output_chars <= MAX_OUTPUT_CHARS, "a bounded output"),
            (tool.risk == SENSITIVE and tool.summary is None, "a summary to approve"),
        ]
        for broken, needs in problems:
            if broken:
                raise RuntimeError(f"tool {key!r} needs {needs}")


# Last: the built-in tools use the types above.
from app.modules.tools.builtin import TOOLS as _BUILT_IN  # noqa: E402
from app.modules.tools.memory_tool import SAVE_MEMORY_NOTE  # noqa: E402

_TOOLS: Mapping[str, ToolSpec] = MappingProxyType(
    {tool.name: tool for tool in (*_BUILT_IN, SAVE_MEMORY_NOTE)}
)
