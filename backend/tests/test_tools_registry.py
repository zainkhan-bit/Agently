"""The tool registry and the checks a model's tool call must pass before anything runs."""

import hashlib

import pytest
from pydantic import BaseModel, ConfigDict

from app.main import create_app
from app.modules.providers.contract import ToolCall
from app.modules.tools import registry
from app.modules.tools.registry import LOW, ToolSpec, check_registry, get_registry
from app.modules.tools.validation import (
    Accepted,
    NeedsApproval,
    Refused,
    canonical,
    check_call,
    fingerprint,
)
from tests.tool_helpers import STRICT, Text

ENABLED = ["echo", "danger", "big"]


def call(name: str, arguments: str) -> ToolCall:
    return ToolCall("1", name, arguments)


def test_the_real_registry_holds_the_built_in_tools_and_cannot_be_written() -> None:
    tools = get_registry()
    assert sorted(tools) == ["calculator", "current_time", "save_memory_note"]
    with pytest.raises(TypeError):
        tools["shell"] = None  # type: ignore[index]
    check_registry(tools)


def spec(**changes) -> ToolSpec:
    values = {
        "name": "echo",
        "description": "Repeats text.",
        "arguments": Text,
        "risk": LOW,
        "timeout_seconds": 5,
        "max_output_chars": 100,
        "handler": lambda context, arguments: "",
    }
    return ToolSpec(**(values | changes))


class Loose(BaseModel):
    text: str


class Lax(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


@pytest.mark.parametrize(
    ("changes", "needs"),
    [
        ({"name": "Shell"}, "name"),
        ({"name": "x"}, "name"),
        ({"description": ""}, "description"),
        ({"arguments": Loose}, "unknown fields"),
        ({"arguments": Lax}, "strict"),
        ({"risk": "high"}, "risk"),
        ({"timeout_seconds": 0}, "timeout"),
        ({"timeout_seconds": 26}, "timeout"),
        ({"max_output_chars": 4_001}, "bounded output"),
    ],
)
def test_a_tool_that_breaks_the_rules_stops_startup(changes, needs) -> None:
    tool = spec(**changes)
    with pytest.raises(RuntimeError, match=needs):
        check_registry({tool.name: tool})


def test_a_tool_must_be_listed_under_its_own_name() -> None:
    with pytest.raises(RuntimeError, match="name"):
        check_registry({"other": spec()})


def test_startup_checks_the_registry(monkeypatch) -> None:
    monkeypatch.setattr(registry, "_TOOLS", {"echo": spec(arguments=Loose)})
    with pytest.raises(RuntimeError, match="unknown fields"):
        create_app()


def test_the_schema_offered_is_generated_from_the_validator() -> None:
    definition = spec().definition()
    assert definition.name == "echo"
    assert definition.parameters["additionalProperties"] is False
    assert definition.parameters["required"] == ["text"]


def test_a_valid_call_gives_validated_arguments(fake_tools) -> None:
    result = check_call(call("echo", '{"text": "hi"}'), ENABLED, get_registry())
    assert isinstance(result, Accepted)
    assert result.tool.name == "echo" and result.arguments.text == "hi"


@pytest.mark.parametrize(
    ("name", "arguments", "code"),
    [
        ("shell", "{}", "tool_not_found"),
        (None, "{}", "tool_not_found"),
        ("other", "{}", "tool_not_enabled"),
        ("danger", "{}", "invalid_arguments"),
        ("echo", '{"text": "hi", "admin": true}', "invalid_arguments"),
        ("echo", '{"text": 5}', "invalid_arguments"),
        ("echo", "{}", "invalid_arguments"),
        ("echo", '{"text": "hi"', "invalid_arguments"),
        ("echo", '["hi"]', "invalid_arguments"),
        ("echo", None, "invalid_arguments"),
        ("echo", '{"text": "' + "x" * 9_000 + '"}', "invalid_arguments"),
    ],
)
def test_a_refused_call_gets_only_a_fixed_code(fake_tools, name, arguments, code) -> None:
    result = check_call(call(name, arguments), ENABLED, get_registry())
    assert result == Refused(code)


def test_a_sensitive_tool_is_refused_even_when_enabled_and_valid(fake_tools) -> None:
    result = check_call(call("danger", '{"text": "x"}'), ["danger"], get_registry())
    assert isinstance(result, NeedsApproval)
    assert result.tool.name == "danger" and result.arguments.text == "x"


def test_the_same_call_gives_the_same_fingerprint(fake_tools) -> None:
    first = check_call(call("echo", '{"text": "hi"}'), ENABLED, get_registry())
    second = check_call(call("echo", '{ "text":"hi" }'), ENABLED, get_registry())
    same = fingerprint("echo", canonical(first.arguments))
    assert same == fingerprint("echo", canonical(second.arguments))
    assert len(same) == 64 and int(same, 16) >= 0
    assert same != fingerprint("echo", '{"text":"ho"}')
    assert same != fingerprint("other", canonical(first.arguments))
    assert same != hashlib.sha256(b'echo\x00{"text":"hi"}').hexdigest()


def test_the_fingerprint_uses_the_configured_key(configure) -> None:
    configure(tool_fingerprint_key="a" * 32)
    first = fingerprint("echo", "{}")
    configure(tool_fingerprint_key="b" * 32)
    assert fingerprint("echo", "{}") != first


def test_the_test_tools_follow_the_rules(fake_tools) -> None:
    check_registry(get_registry())
    assert STRICT["extra"] == "forbid"
