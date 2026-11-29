"""A provider for development and tests. Deterministic, offline, and not an AI.

It repeats what people typed, so hostile text comes back as hostile output.

When it is offered tools, each line of the person's message that holds ``[[tool:<name> <json>]]``
directives is one round of tool calls, asked for in order, so typed text becomes the model's tool
calls exactly as typed, hostile ones included. Without tools offered, or with every directive
asked for, it answers in text and quotes the tool results it was given. The ``tool_loop`` scenario
asks again on every call while tools are offered.
"""

import html
import json
import re
import threading
import time
from collections.abc import Sequence

from app.modules.providers.contract import (
    Completion,
    Message,
    ProviderError,
    ProviderRateLimitError,
    ProviderRefusedError,
    ProviderTimeoutError,
    Role,
    Stream,
    TextPiece,
    ToolCall,
    ToolDefinition,
)

CHARACTERS_PER_TOKEN = 4
CHARACTERS_PER_PIECE = 20
SLOW_PIECE_SECONDS = 0.4
_ANSWER = re.compile(r'<user_answer field="(\w+)">\n(.*?)\n</user_answer>', re.DOTALL)
# The person's message ends the last turn; excerpts of the agent's documents may come before it.
_CHAT = re.compile(r"<user_message>\n(.*)\n</user_message>\Z", re.DOTALL)
_DIRECTIVE = re.compile(r"\[\[tool:(\S+) (.*?)\]\]")
TOOL_ROUND_TEXT = "Using a tool.\n"
_FAILURES = {
    "timeout": ProviderTimeoutError,
    "rate_limited": ProviderRateLimitError,
    "unavailable": ProviderError,
    "refused": ProviderRefusedError,
}


class MockProvider:
    def __init__(self, scenario: str = "ok") -> None:
        self._scenario = scenario

    def complete(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        tools: Sequence[ToolDefinition] = (),
    ) -> Completion:
        if self._scenario in _FAILURES:
            raise _FAILURES[self._scenario]()
        calls = self._tool_calls(messages, tools) if tools else ()
        text = TOOL_ROUND_TEXT if calls else self._text(messages)
        text = text[: max_output_tokens * CHARACTERS_PER_TOKEN]
        return Completion(
            text=text,
            input_tokens=_fake_tokens("".join(message.content for message in messages)),
            output_tokens=_fake_tokens(text),
            tool_calls=calls,
        )

    def stream(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        cancel: threading.Event | None = None,
        tools: Sequence[ToolDefinition] = (),
    ) -> Stream:
        completion = self.complete(
            messages,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
            tools=tools,
        )
        cancel = cancel or threading.Event()
        # Like a real provider: the timeout covers the whole stream, from the first next().
        deadline = time.monotonic() + timeout_seconds
        for start in range(0, len(completion.text), CHARACTERS_PER_PIECE):
            if self._scenario == "slow":  # time to watch it arrive, or to stop it
                left = deadline - time.monotonic()
                if cancel.wait(max(0.0, min(SLOW_PIECE_SECONDS, left))):
                    raise ProviderError()
                if time.monotonic() >= deadline:
                    raise ProviderTimeoutError()
            elif cancel.is_set():
                raise ProviderError()
            yield TextPiece(completion.text[start : start + CHARACTERS_PER_PIECE])
        yield completion

    def _tool_calls(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> tuple[ToolCall, ...]:
        """The next round of the person's directives, or none when all were asked for."""
        last = _last_user(messages)
        chat = _CHAT.search(messages[last].content)
        typed = html.unescape(chat[1]) if chat else ""
        rounds = [found for line in typed.splitlines() if (found := _DIRECTIVE.findall(line))]
        later = messages[last + 1 :]
        asked = sum(len(message.tool_calls) for message in later)
        done = sum(1 for message in later if message.tool_calls)
        if self._scenario == "tool_loop":
            batch = rounds[0][:1] if rounds else [(tools[0].name, "{}")]
        elif done < len(rounds):
            batch = rounds[done]
        else:
            return ()
        return tuple(
            ToolCall(f"call_{asked + number}", name, arguments)
            for number, (name, arguments) in enumerate(batch, start=1)
        )

    def _text(self, messages: Sequence[Message]) -> str:
        last = _last_user(messages)
        chat = _CHAT.search(messages[last].content)
        if chat:
            if self._scenario == "malformed":
                return " \n "
            answer = f"Sample answer, made without AI. You wrote:\n\n{html.unescape(chat[1])}"
            results = [m.content for m in messages[last + 1 :] if m.role == Role.TOOL]
            if results:
                answer += "\n\nTool results:\n" + "\n".join(results)
            return answer
        if self._scenario == "malformed":
            return "Sure! Here is your agent: {"
        prompt = messages[-1].content
        answers = {field: html.unescape(text) for field, text in _ANSWER.findall(prompt)}
        draft: dict[str, object] = {
            "name": "Sample agent",
            "purpose": answers.get("purpose", "")[:500],
            "description": "A sample draft made without AI.",
            "instructions": "\n\n".join(
                f"{field.capitalize()}:\n{text}" for field, text in answers.items() if text
            ),
        }
        if self._scenario == "extra_field":
            draft["tools"] = ["shell"]
        return json.dumps(draft, ensure_ascii=False)


def _last_user(messages: Sequence[Message]) -> int:
    return max(
        (i for i, message in enumerate(messages) if message.role == Role.USER),
        default=len(messages) - 1,
    )


def _fake_tokens(text: str) -> int:
    return -(-len(text) // CHARACTERS_PER_TOKEN)
