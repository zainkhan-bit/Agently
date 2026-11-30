"""What every model provider must do. Knows nothing about what the text is used for."""

import threading
import uuid
from collections.abc import Generator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from app.core.errors import AppError


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"  # what a tool returned, or why it did not run: untrusted data


@dataclass(frozen=True)
class ToolCall:
    """A model's wish to use a tool. Untrusted: asking for something permits nothing."""

    id: str
    name: str = field(repr=False)
    arguments: str = field(repr=False)  # JSON text, unchecked
    # Opaque to everyone but the adapter that made it, which must send it back with the call.
    signature: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ToolDefinition:
    """A tool offered to the model for one call. Comes from the server's registry only."""

    name: str
    description: str
    parameters: dict  # JSON schema of the arguments


@dataclass(frozen=True)
class Message:
    role: Role
    content: str = field(repr=False)  # private text must not reach logs
    # On an assistant message: the tools it asked for. On a tool message: which call it answers.
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None

    def __post_init__(self) -> None:
        Role(self.role)  # raises for anything else
        if self.tool_calls and self.role != Role.ASSISTANT:
            raise ValueError("only assistant messages ask for tools")
        if (self.tool_call_id is not None) != (self.role == Role.TOOL):
            raise ValueError("a tool message, and only a tool message, answers a tool call")


@dataclass(frozen=True)
class Completion:
    """The text is untrusted: whoever called decides what may be done with it."""

    text: str = field(repr=False)
    input_tokens: int
    output_tokens: int  # thinking included
    tool_calls: tuple[ToolCall, ...] = ()
    # Set by the spending limit: the provider_spend row this call settled, for the usage ledger.
    spend_id: uuid.UUID | None = field(default=None, compare=False)


@dataclass(frozen=True)
class TextPiece:
    """Part of an answer. Untrusted, and the rest may still fail."""

    text: str = field(repr=False)


Stream = Generator[TextPiece | Completion, None, None]


class Provider(Protocol):
    def complete(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        tools: Sequence[ToolDefinition] = (),
    ) -> Completion:
        """Answer within the timeout and the token limit, or raise a ProviderError.

        Must not retry by itself, and must not log messages or text. The model may ask for the
        ``tools`` offered only, and a Completion with tool calls is a request, never permission.
        """
        ...

    def stream(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        cancel: threading.Event | None = None,
        tools: Sequence[ToolDefinition] = (),
    ) -> Stream:
        """Like ``complete``, in pieces. The last item is a Completion with the whole text.

        Nothing is sent before the first ``next()``, which starts the timeout for the whole
        stream. ``close()`` cancels; the provider may still charge for a cancelled call.
        ``cancel`` may be set from another thread: a ``next()`` waiting for the model then
        ends within about a second, with a ProviderError, and the call is cancelled.
        """
        ...


class ProviderError(AppError):
    """Messages are fixed, so nothing a provider says reaches people or logs."""

    status_code = 503
    code = "provider_unavailable"
    message = "The AI provider is not available right now. Please try again later."
    # True only when nothing was sent, or the provider refused it before doing any work.
    uncharged = False

    def __init__(self, *, uncharged: bool = False) -> None:
        super().__init__()
        self.uncharged = uncharged


class ProviderTimeoutError(ProviderError):
    status_code = 504
    code = "provider_timeout"
    message = "The AI provider took too long to answer. Please try again."


class ProviderRateLimitError(ProviderError):
    code = "provider_rate_limited"
    message = "The AI provider is receiving too many requests. Please wait and try again."


class ProviderNotConfiguredError(ProviderError):
    code = "provider_not_configured"
    message = "No AI provider is set up."


class ProviderSetupError(ProviderError):
    """The provider refused the key, the account or the model: only the operator can help."""

    code = "provider_setup"
    message = "The AI provider refused this server's setup. Its operator must check the settings."


class ProviderRefusedError(ProviderError):
    status_code = 502
    code = "provider_refused"
    message = "The AI provider declined to answer. Please change your text and try again."


class ProviderBudgetError(ProviderError):
    code = "provider_budget"
    message = "This server has reached its AI spending limit. Please try again later."


# What callers may pass on. Anything else may carry private text and becomes a ProviderError.
KNOWN_ERRORS: tuple[type[ProviderError], ...] = (
    ProviderError,
    ProviderTimeoutError,
    ProviderRateLimitError,
    ProviderNotConfiguredError,
    ProviderSetupError,
    ProviderRefusedError,
    ProviderBudgetError,
)
