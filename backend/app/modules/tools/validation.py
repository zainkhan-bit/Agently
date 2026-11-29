"""Whether a tool call from the model may run. The model is untrusted: asking permits nothing.

The answer is a fixed error code or the validated arguments. Nothing the model sent is ever part
of an error, a log line or a record: records keep only its size and a keyed fingerprint.
"""

import hashlib
import hmac
import json
import secrets
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.modules.providers.contract import ToolCall
from app.modules.tools.registry import LOW, ToolSpec

MAX_ARGUMENT_BYTES = 8_192

# The only things the model is told when a call does not give a result.
NOT_FOUND = "tool_not_found"
NOT_ENABLED = "tool_not_enabled"
INVALID_ARGUMENTS = "invalid_arguments"
APPROVAL_REQUIRED = "approval_required"
APPROVAL_DENIED = "approval_denied"
APPROVAL_EXPIRED = "approval_expired"
TIMEOUT = "tool_timeout"
OUTPUT_TOO_LARGE = "tool_output_too_large"
FAILED = "tool_failed"
LIMIT_REACHED = "tool_limit_reached"
SKIPPED = "tool_skipped"
ERROR_CODES = (
    NOT_FOUND,
    NOT_ENABLED,
    INVALID_ARGUMENTS,
    APPROVAL_REQUIRED,
    TIMEOUT,
    OUTPUT_TOO_LARGE,
    FAILED,
    LIMIT_REACHED,
    SKIPPED,
    APPROVAL_DENIED,
    APPROVAL_EXPIRED,
)

_PROCESS_KEY = secrets.token_bytes(32)  # outside production, when no key is configured


@dataclass(frozen=True)
class Accepted:
    tool: ToolSpec
    arguments: BaseModel = field(repr=False)


@dataclass(frozen=True)
class NeedsApproval:
    """Valid, enabled and sensitive: it may run only once the person approves these arguments."""

    tool: ToolSpec
    arguments: BaseModel = field(repr=False)


@dataclass(frozen=True)
class Refused:
    code: str


def check_call(
    call: ToolCall, enabled: Collection[str], tools: Mapping[str, ToolSpec]
) -> Accepted | NeedsApproval | Refused:
    """In order: the tool exists, this agent version enabled it, and the arguments are exactly
    what its schema allows. A sensitive tool then needs the person's approval before it runs."""
    tool = tools.get(call.name) if isinstance(call.name, str) else None
    if tool is None:
        return Refused(NOT_FOUND)
    if call.name not in enabled:
        return Refused(NOT_ENABLED)
    if not isinstance(call.arguments, str) or len(call.arguments.encode()) > MAX_ARGUMENT_BYTES:
        return Refused(INVALID_ARGUMENTS)
    try:
        arguments = tool.arguments.model_validate_json(call.arguments)
    except ValidationError:
        arguments = None  # the error quotes the input: dropped here, never raised or logged
    if arguments is None:
        return Refused(INVALID_ARGUMENTS)
    if tool.risk != LOW:
        return NeedsApproval(tool, arguments)
    return Accepted(tool, arguments)


def canonical(arguments: BaseModel) -> str:
    """The same arguments always give the same text, whatever order the model wrote them in."""
    return json.dumps(
        arguments.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def fingerprint(name: str, payload: str) -> str:
    """Recognises the same call again without keeping what it said."""
    key = get_settings().tool_fingerprint_key
    secret = key.get_secret_value().encode() if key is not None else _PROCESS_KEY
    message = name.encode(errors="replace") + b"\x00" + payload.encode(errors="replace")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()
