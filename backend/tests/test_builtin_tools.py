"""The built-in tools: a calculator that never evaluates code, and the current time in a zone."""

import ast
import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.modules.tools import builtin
from app.modules.tools.builtin import TOOLS, calculate, current_time
from app.modules.tools.registry import LOW, check_registry, get_registry


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("2 + 3 * 4", "14"),
        ("(2+3)^2", "25"),
        ("2 ** 10", "1024"),
        ("2 ^ 3 ^ 2", "512"),  # right to left
        ("-2 ^ 2", "-4"),
        ("10 / 4", "2.5"),
        ("7 % 3", "1"),
        ("sqrt(2)", "1.41421356237"),
        ("abs(-3.5)", "3.5"),
        ("round(3.14159, 2)", "3.14"),
        ("round(2.5)", "2"),
        (".5 + 1.", "1.5"),
        ("1234567 * 7654321", "9449772114007"),
        ("0.1 + 0.2", "0.3"),
        ("2 ^ -1", "0.5"),
        ("  12  ", "12"),
    ],
)
def test_arithmetic(expression, result) -> None:
    assert calculate(expression) == result


@pytest.mark.parametrize(
    ("expression", "error"),
    [
        ("1 / 0", "division by zero"),
        ("5 % 0", "division by zero"),
        ("0 ^ -1", "division by zero"),
        ("sqrt(-1)", "the result is not a real number"),
        ("(-8) ^ 0.5", "the result is not a real number"),
        ("2 ^ 99999", "the exponent is too large"),
        ("10 ^ 999", "the result is too large"),
        ("10 ^ 99 * 10 ^ 99", "the result is too large"),
        ("1e5", "not well formed"),
        ("__import__('os')", "only numbers"),
        ("os.system('x')", "only numbers"),
        ("(1).__class__", "only numbers"),
        ("exp(1)", "only numbers"),
        ("x + 1", "only numbers"),
        ("2 +", "not well formed"),
        ("(2", "not well formed"),
        ("2 3", "not well formed"),
        ("sqrt(1, 2)", "sqrt takes one number"),
        ("round(1, 2, 3)", "round takes one or two numbers"),
        ("round(1, 0.5)", "round takes 0 to 12 digits"),
        ("", "the expression is empty"),
        ("1+" * 60 + "1", "the expression is too long"),
        ("(" * 25 + "1" + ")" * 25, "nested too deeply"),
        ("-" * 30 + "1", "nested too deeply"),
        ("x" * 201, "the expression is too long"),
    ],
)
def test_bad_expressions_give_a_fixed_error(expression, error) -> None:
    result = calculate(expression)
    assert result.startswith("Error: ") and error in result
    assert "import" not in result and "os" not in result.removeprefix("Error: ").split()


def test_the_tools_never_evaluate_code() -> None:
    tree = ast.parse(Path(builtin.__file__).read_text(encoding="utf-8"))
    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    forbidden = {"eval", "exec", "compile", "__import__", "getattr", "setattr", "open"}
    assert not called & forbidden
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in (node.names if isinstance(node, ast.Import) else [ast.alias(node.module)])
    }
    assert imported <= {"math", "re", "datetime", "functools", "zoneinfo", "pydantic", "app"}


def test_the_time_in_a_zone(monkeypatch) -> None:
    monkeypatch.setattr(builtin.clock, "now", lambda: datetime(2026, 11, 29, 13, 0, tzinfo=UTC))
    assert current_time("Asia/Karachi") == "2026-11-29 18:00 (Sunday), UTC+05:00, Asia/Karachi"
    assert current_time("UTC") == "2026-11-29 13:00 (Sunday), UTC+00:00, UTC"
    assert current_time("America/St_Johns").endswith("UTC-03:30, America/St_Johns")


@pytest.mark.parametrize(
    "zone", ["Mars/Base", "../../etc/passwd", "/etc/localtime", "C:\\Windows", "", "Europe/"]
)
def test_an_unknown_zone_gives_a_fixed_error(zone) -> None:
    assert current_time(zone) == "Error: unknown time zone"


@pytest.mark.parametrize("zone", ["CON", "NUL", "AUX", "Factory2", "Europe/Atlantis"])
def test_only_listed_zones_are_ever_opened(monkeypatch, zone) -> None:
    opened = []
    monkeypatch.setattr(builtin, "ZoneInfo", lambda name: opened.append(name))
    assert current_time(zone) == "Error: unknown time zone"
    assert opened == []


def test_the_tools_use_no_network(monkeypatch) -> None:
    def refuse(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    assert calculate("1+1") == "2"
    assert current_time("Europe/London").endswith("Europe/London")


def test_the_registry_holds_the_two_low_risk_tools_and_one_sensitive() -> None:
    tools = get_registry()
    assert sorted(tools) == ["calculator", "current_time", "save_memory_note"]
    assert [tool.risk for tool in TOOLS] == [LOW, LOW]
    assert tools["save_memory_note"].risk == "sensitive"
    assert all(tool.max_output_chars <= 200 and tool.timeout_seconds <= 2 for tool in TOOLS)
    check_registry(tools)


def test_the_schemas_offered_forbid_unknown_fields() -> None:
    schema = get_registry()["calculator"].definition().parameters
    assert schema["additionalProperties"] is False
    assert schema["properties"]["expression"]["maxLength"] == 200
    assert get_registry()["current_time"].definition().parameters.get("required") is None
