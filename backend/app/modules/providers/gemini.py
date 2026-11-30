"""Google Gemini over REST.

The key is only ever in the ``x-goog-api-key`` header: not in a URL, log line or exception. Nothing
Google sends is logged, except the HTTP status and a refusal reason from a fixed list.
"""

import contextvars
import json
import logging
import queue
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.logs import silence_http_libraries
from app.modules.providers.contract import (
    KNOWN_ERRORS,
    Completion,
    Message,
    ProviderError,
    ProviderRateLimitError,
    ProviderRefusedError,
    ProviderSetupError,
    ProviderTimeoutError,
    Role,
    Stream,
    TextPiece,
    ToolCall,
    ToolDefinition,
)
from app.modules.providers.models import ModelSpec

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com"
MAX_RESPONSE_BYTES = 4_000_000
MAX_ERROR_BYTES = 64_000
CANCEL_CHECK_SECONDS = 0.25
# A worker can outlive its call (a stuck name lookup), so it keeps its place until it ends.
_workers = threading.BoundedSemaphore(16)

_REFUSALS = {"SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}
# Refused before any work. Our inference from what the statuses mean, not a Google promise.
_UNCHARGED = {401, 402, 403, 404, 429}
_BLOCKS = {"SAFETY", "OTHER", "BLOCKLIST", "PROHIBITED_CONTENT", "IMAGE_SAFETY"}


class GeminiProvider:
    def __init__(
        self,
        api_key: str,
        spec: ModelSpec,
        *,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        silence_http_libraries()
        self._api_key = api_key
        self._spec = spec
        self._base_url = base_url
        self._transport = transport

    def __repr__(self) -> str:
        return f"GeminiProvider({self._spec.name})"

    def complete(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        tools: Sequence[ToolDefinition] = (),
    ) -> Completion:
        stream = self.stream(
            messages,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
            tools=tools,
        )
        try:
            for item in stream:
                if isinstance(item, Completion):
                    return item
        finally:
            stream.close()
        raise ProviderError()

    def stream(
        self,
        messages: Sequence[Message],
        *,
        timeout_seconds: float,
        max_output_tokens: int,
        cancel: threading.Event | None = None,
        tools: Sequence[ToolDefinition] = (),
    ) -> Stream:
        deadline = time.monotonic() + timeout_seconds
        url, body = self.request(messages, max_output_tokens, tools)
        if not self._spec.streaming or timeout_seconds <= 0:
            raise ProviderError(uncharged=True)
        if not _workers.acquire(blocking=False):
            logger.warning("gemini call refused (no free worker)")
            raise ProviderError(uncharged=True)
        call = _Call(self._client, timeout_seconds, deadline, url, body, cancel)
        try:
            threading.Thread(
                target=contextvars.copy_context().run, args=(call.run,), name="gemini", daemon=True
            ).start()
        except BaseException:
            _workers.release()
            raise
        try:
            yield from _read(call)
        finally:
            call.cancelled.set()

    def request(
        self,
        messages: Sequence[Message],
        max_output_tokens: int,
        tools: Sequence[ToolDefinition] = (),
    ) -> tuple[str, dict[str, Any]]:
        """The URL and body. Neither holds the key."""
        if not 0 < max_output_tokens <= self._spec.max_output_tokens:
            raise ProviderError(uncharged=True)
        body: dict[str, Any] = {
            "contents": _contents(messages, native_tools=bool(tools)),
            "generationConfig": {
                "maxOutputTokens": max_output_tokens,
                "thinkingConfig": {"thinkingLevel": self._spec.thinking_level},
            },
            # Keeps the call out of the project's own request log in AI Studio.
            "store": False,
        }
        system = [{"text": m.content} for m in messages if m.role == Role.SYSTEM]
        if system:
            body["systemInstruction"] = {"parts": system}
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "parameters": _schema(tool.parameters),
                        }
                        for tool in tools
                    ]
                }
            ]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}
        url = f"{self._base_url}/v1beta/models/{self._spec.name}:streamGenerateContent?alt=sse"
        return url, body

    def _client(self, timeout_seconds: float) -> httpx.Client:
        return httpx.Client(
            headers={"x-goog-api-key": self._api_key, "Accept-Encoding": "identity"},
            timeout=timeout_seconds,  # each step; the deadline covers the whole call
            transport=self._transport,
            follow_redirects=False,  # the key must not follow
            trust_env=False,  # no proxy or credentials from the environment
        )


@dataclass(frozen=True)
class _Failure:
    error: type[ProviderError] = ProviderError
    uncharged: bool = False


class _Call:
    """One request, made on a worker thread. Hands over parsed events, then one error or None."""

    def __init__(
        self,
        new_client,
        timeout_seconds: float,
        deadline: float,
        url: str,
        body,
        stop: threading.Event | None = None,
    ) -> None:
        self._new_client = new_client
        self._timeout = timeout_seconds
        self._url = url
        self._body = body
        self.deadline = deadline
        self.cancelled = threading.Event()
        self.stop = stop or threading.Event()  # the caller's: set from outside, never here
        self.items: queue.Queue[Any] = queue.Queue(maxsize=64)

    def run(self) -> None:
        try:
            result: _Failure | None = _Failure()
            try:
                result = self._events()
            except httpx.ConnectTimeout:
                result = _Failure(ProviderTimeoutError, uncharged=True)
            except httpx.ConnectError:
                result = _Failure(uncharged=True)
            except httpx.TimeoutException:
                result = _Failure(ProviderTimeoutError)
            except Exception:  # noqa: BLE001, S110 - may hold the key or private text
                pass
            self._put(result)
        finally:
            _workers.release()

    def _events(self) -> _Failure | None:
        with (
            self._new_client(self._timeout) as client,
            client.stream("POST", self._url, json=self._body) as response,
        ):
            if response.status_code != 200:
                return self._refused(response)
            received, buffer = 0, b""
            for chunk in response.iter_raw():
                received += len(chunk)
                if self._over():
                    return _Failure(ProviderTimeoutError)
                if received > MAX_RESPONSE_BYTES:
                    return _Failure()
                *lines, buffer = (buffer + chunk).split(b"\n")
                for line in lines:
                    self._event(line)
            self._event(buffer)
        return None

    def _event(self, line: bytes) -> None:
        if line.startswith(b"data:"):
            self._put(json.loads(line[5:]))

    def _refused(self, response: httpx.Response) -> _Failure:
        body = b""
        for chunk in response.iter_raw():
            body += chunk
            if len(body) > MAX_ERROR_BYTES or self._over():
                break
        logger.warning("gemini call failed (http %d)", response.status_code)
        error = _error_for(response.status_code, body)
        return _Failure(error, uncharged=response.status_code in _UNCHARGED)

    def _over(self) -> bool:
        return self.cancelled.is_set() or time.monotonic() >= self.deadline

    def _put(self, item: Any) -> None:
        while not self._over():
            try:
                self.items.put(item, timeout=0.1)
                return
            except queue.Full:
                continue


def _read(call: _Call) -> Stream:
    text: list[str] = []
    calls: list[ToolCall] = []
    usage: Any = None
    finished = False
    while True:
        # Raised outside the except blocks: there, the error would keep private text as context.
        failure: _Failure | None = None
        event: Any = None
        piece = ""
        try:
            event = _wait(call)
        except queue.Empty:
            failure = _Failure(ProviderTimeoutError)
        except _Cancelled:
            failure = _Failure()
        if failure is None and time.monotonic() >= call.deadline:
            failure = _Failure(
                ProviderTimeoutError
            )  # also when the caller took too long to come back
        if failure is None and event is None:
            break
        if failure is None and isinstance(event, _Failure):
            failure = event
        elif failure is None:
            try:
                piece, done, counts, found = _parse(event, len(calls))
                calls += found
                finished = finished or done
                usage = counts or usage
            except Exception as error:  # noqa: BLE001 - includes any undocumented shape
                failure = _Failure(type(error) if type(error) in KNOWN_ERRORS else ProviderError)
        if failure is not None:
            raise failure.error(uncharged=failure.uncharged)
        if piece:
            text.append(piece)
            yield TextPiece(piece)
    tokens = _tokens(usage)
    if not finished or tokens is None:
        raise ProviderError()  # cut off, or of unknown cost
    yield Completion("".join(text), *tokens, tool_calls=tuple(calls))


class _Cancelled(Exception):
    pass


def _wait(call: _Call) -> Any:
    """The next item, looking now and then whether the caller cancelled."""
    while True:
        if call.stop.is_set():
            raise _Cancelled()
        left = call.deadline - time.monotonic()
        try:
            return call.items.get(timeout=max(0.0, min(CANCEL_CHECK_SECONDS, left)))
        except queue.Empty:
            if left <= CANCEL_CHECK_SECONDS:
                raise


# Ids this adapter makes up when Gemini sends none; those are not sent back.
LOCAL_ID = "local_"


def _contents(messages: Sequence[Message], *, native_tools: bool) -> list[dict[str, Any]]:
    """The conversation as Gemini turns. With tools offered, tool calls and results go as
    function parts, each call with its thought signature. Without, as plain text: no function
    may be declared then, and the model only needs to read what happened."""
    turns: list[dict[str, Any]] = []
    names: dict[str, str] = {}  # which tool each call id asked for

    def add(role: str, parts: list[dict[str, Any]]) -> None:
        if turns and turns[-1]["role"] == role:
            turns[-1]["parts"].extend(parts)  # one turn per side, in order
        else:
            turns.append({"role": role, "parts": parts})

    for m in messages:
        if m.role == Role.SYSTEM:
            continue
        if m.role == Role.USER:
            add("user", [{"text": m.content}])
        elif m.role == Role.ASSISTANT:
            parts: list[dict[str, Any]] = [{"text": m.content}] if m.content else []
            for call in m.tool_calls:
                names[call.id] = call.name
                if native_tools:
                    function = {"name": call.name, "args": _arguments(call.arguments)}
                    if not call.id.startswith(LOCAL_ID):
                        function["id"] = call.id  # Gemini's own: it matches the response
                    part: dict[str, Any] = {"functionCall": function}
                    if call.signature:
                        part["thoughtSignature"] = call.signature
                    parts.append(part)
                else:
                    parts.append({"text": "(Asked to use a tool.)"})
            add("model", parts or [{"text": ""}])
        elif native_tools:
            response = {"name": names.get(m.tool_call_id, ""), "response": {"result": m.content}}
            if not m.tool_call_id.startswith(LOCAL_ID):
                response["id"] = m.tool_call_id
            add("user", [{"functionResponse": response}])
        else:
            add("user", [{"text": m.content}])
    return turns


def _arguments(text: str) -> dict[str, Any]:
    """The arguments as Gemini sent them: an object, made into text by this adapter."""
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# The part of JSON schema that Gemini's function declarations take. The server checks the rest.
_SCHEMA_KEYS = {
    "type",
    "description",
    "enum",
    "format",
    "nullable",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "required",
}


def _schema(schema: Any) -> Any:
    if not isinstance(schema, dict):
        return schema
    reduced = {key: value for key, value in schema.items() if key in _SCHEMA_KEYS}
    if "properties" in schema:
        reduced["properties"] = {
            name: _schema(value) for name, value in schema["properties"].items()
        }
    if "items" in schema:
        reduced["items"] = _schema(schema["items"])
    return reduced


def _function_calls(parts: list[Any], seen: int) -> list[ToolCall]:
    """The model's function calls, untrusted. A shape this code does not know is an error."""
    calls = []
    for part in parts:
        if "toolCall" in part:
            raise ProviderError()  # server-side tools were never offered
        if "functionCall" not in part:
            continue
        found = part["functionCall"]
        name, arguments = found.get("name"), found.get("args", {})
        signature = part.get("thoughtSignature")
        call_id = found.get("id") or f"{LOCAL_ID}{seen + len(calls) + 1}"
        if not (
            isinstance(name, str)
            and isinstance(arguments, dict)
            and isinstance(call_id, str)
            and (signature is None or isinstance(signature, str))
        ):
            raise ProviderError()
        text = json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))
        calls.append(ToolCall(call_id, name, text, signature))
    return calls


def _parse(event: dict[str, Any], seen: int = 0) -> tuple[str, bool, Any, list[ToolCall]]:
    if "error" in event:
        raise _error_for(int(event["error"].get("code", 500)), json.dumps(event).encode())()
    block = event.get("promptFeedback", {}).get("blockReason")
    if block:
        # The set's own word, never text from outside.
        logger.warning("gemini refused (prompt: %s)", block if block in _BLOCKS else "unknown")
        raise ProviderRefusedError()
    usage = event.get("usageMetadata")
    candidates = event.get("candidates")
    if not candidates:
        return "", False, usage, []
    candidate = candidates[0]
    parts = candidate.get("content", {}).get("parts", [])
    piece = ""
    for part in parts:
        if not part.get("thought"):
            piece += part.get("text", "")
    calls = _function_calls(parts, seen)
    reason = candidate.get("finishReason")
    if reason in _REFUSALS:
        logger.warning("gemini refused (answer: %s)", reason)
        raise ProviderRefusedError()
    if reason not in (None, "STOP", "MAX_TOKENS"):
        raise ProviderError()
    return piece, reason is not None, usage, calls


def _tokens(usage: Any) -> tuple[int, int] | None:
    """Input and output tokens, or None when the cost cannot be known."""
    if not isinstance(usage, dict):
        return None
    names = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount", "totalTokenCount")
    counts = [usage.get(name, 0) for name in names]
    if not all(type(count) is int and 0 <= count < 10**9 for count in counts):
        return None
    prompt, candidates, thoughts, total = counts
    if prompt == 0 or total == 0:
        return None
    return prompt, max(candidates + thoughts, total - prompt)


def _error_for(status: int, body: bytes) -> type[ProviderError]:
    if status == 429:
        return ProviderRateLimitError
    if status in (408, 504):
        return ProviderTimeoutError
    if status in (401, 402, 403, 404) or (status == 400 and b"API_KEY_INVALID" in body):
        return ProviderSetupError
    return ProviderError
