"""The built-in tools. Low risk: no network, no files, no database, nothing changes.

The calculator reads an expression with its own small parser. Nothing is ever evaluated as code:
no eval, exec or compile, no names except three functions, no attributes. Every limit is checked
before the work it bounds, so a hostile expression costs as little as a harmless one.

Errors are short fixed texts returned as the tool's output, so the model can explain them. They
never repeat what was typed.
"""

import math
import re
from datetime import timedelta
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from pydantic import BaseModel, ConfigDict, Field

from app.core import clock
from app.modules.tools.registry import LOW, ToolContext, ToolSpec

MAX_EXPRESSION_CHARS = 200
MAX_TOKENS = 100
MAX_DEPTH = 20
MAX_EXPONENT = 1_000
MAX_RESULT = 1e100
EXACT_INTEGERS = 1e15  # below this, a whole result is shown without a decimal point

_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d*)?|\.\d+)|(\*\*|[-+*/%^(),])|([a-z]+))")
_FUNCTIONS = {"sqrt": 1, "abs": 1, "round": 2}  # most arguments each takes
_ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2}")


class CalculatorError(Exception):
    """A fixed message for the model. Never carries the expression."""


class Expression(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expression: str = Field(
        max_length=MAX_EXPRESSION_CHARS,
        description="Arithmetic such as (2 + 3) * 4 / 5, 2 ^ 10, sqrt(2), round(3.14159, 2).",
    )


class TimeZone(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    timezone: str = Field(
        default="UTC",
        max_length=64,
        description="An IANA time zone name such as Europe/London or Asia/Karachi. Default UTC.",
    )


def calculate(expression: str) -> str:
    """The result as text, or an error text."""
    try:
        if len(expression) > MAX_EXPRESSION_CHARS:
            raise CalculatorError("the expression is too long")
        value = _Parser(_tokens(expression)).parse()
    except CalculatorError as error:
        return f"Error: {error}"
    return _format(value)


def _tokens(expression: str) -> list[str]:
    tokens: list[str] = []
    position = 0
    text = expression.rstrip()
    while position < len(text):
        found = _TOKEN.match(text, position)
        if found is None or found.end() == position:
            raise CalculatorError("only numbers, + - * / % ^, parentheses, sqrt, abs and round")
        tokens.append(next(group for group in found.groups() if group is not None))
        if len(tokens) > MAX_TOKENS:
            raise CalculatorError("the expression is too long")
        position = found.end()
    if not tokens:
        raise CalculatorError("the expression is empty")
    return ["^" if symbol == "**" else symbol for symbol in tokens]


class _Parser:
    """expression := term (("+" | "-") term)*
    term := unary (("*" | "/" | "%") unary)*
    unary := ("+" | "-") unary | power
    power := atom ("^" unary)?
    atom := number | function "(" expression ("," expression)? ")" | "(" expression ")"
    """

    def __init__(self, tokens: list[str]) -> None:
        self._tokens = tokens
        self._at = 0
        self._depth = 0

    def parse(self) -> float:
        value = self._expression()
        if self._at != len(self._tokens):
            raise CalculatorError("the expression is not well formed")
        return value

    def _peek(self) -> str | None:
        return self._tokens[self._at] if self._at < len(self._tokens) else None

    def _take(self, expected: str | None = None) -> str:
        symbol = self._peek()
        if symbol is None or (expected is not None and symbol != expected):
            raise CalculatorError("the expression is not well formed")
        self._at += 1
        return symbol

    def _deeper(self) -> None:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise CalculatorError("the expression is nested too deeply")

    def _expression(self) -> float:
        self._deeper()
        value = self._term()
        while self._peek() in ("+", "-"):
            value = _checked(value + self._term() if self._take() == "+" else value - self._term())
        self._depth -= 1
        return value

    def _term(self) -> float:
        value = self._unary()
        while self._peek() in ("*", "/", "%"):
            operator, right = self._take(), self._unary()
            if operator != "*" and right == 0:
                raise CalculatorError("division by zero")
            if operator == "*":
                value = _checked(value * right)
            elif operator == "/":
                value = _checked(value / right)
            else:
                value = _checked(math.fmod(value, right))
        return value

    def _unary(self) -> float:
        if self._peek() in ("+", "-"):
            self._deeper()
            sign = -1.0 if self._take() == "-" else 1.0
            value = sign * self._unary()
            self._depth -= 1
            return value
        return self._power()

    def _power(self) -> float:
        base = self._atom()
        if self._peek() != "^":
            return base
        self._take()
        self._deeper()
        exponent = self._unary()
        self._depth -= 1
        if abs(exponent) > MAX_EXPONENT:
            raise CalculatorError("the exponent is too large")
        if base == 0 and exponent < 0:
            raise CalculatorError("division by zero")
        if base < 0 and not exponent.is_integer():
            raise CalculatorError("the result is not a real number")
        try:
            return _checked(math.pow(base, exponent))
        except OverflowError:
            raise CalculatorError("the result is too large") from None

    def _atom(self) -> float:
        symbol = self._take()
        if symbol == "(":
            value = self._expression()
            self._take(")")
            return value
        if symbol in _FUNCTIONS:
            return self._call(symbol)
        if symbol[0].isdigit() or symbol[0] == ".":
            return _checked(float(symbol))
        raise CalculatorError("only numbers, + - * / % ^, parentheses, sqrt, abs and round")

    def _call(self, name: str) -> float:
        self._take("(")
        arguments = [self._expression()]
        while self._peek() == ",":
            self._take()
            arguments.append(self._expression())
        self._take(")")
        if len(arguments) > _FUNCTIONS[name]:
            wanted = "one or two numbers" if name == "round" else "one number"
            raise CalculatorError(f"{name} takes {wanted}")
        value = arguments[0]
        if name == "sqrt":
            if value < 0:
                raise CalculatorError("the result is not a real number")
            return math.sqrt(value)
        if name == "abs":
            return abs(value)
        digits = arguments[1] if len(arguments) == 2 else 0
        if not digits.is_integer() or not 0 <= digits <= 12:
            raise CalculatorError("round takes 0 to 12 digits")
        return _checked(round(value, int(digits)))


def _checked(value: float) -> float:
    if math.isnan(value) or math.isinf(value) or abs(value) > MAX_RESULT:
        raise CalculatorError("the result is too large")
    return value


def _format(value: float) -> str:
    if value.is_integer() and abs(value) < EXACT_INTEGERS:
        return str(int(value))
    return format(value, ".12g")


@cache
def _known_zones() -> frozenset[str]:
    return frozenset(available_timezones())


def current_time(zone_name: str) -> str:
    # Only names the time zone database lists are opened: no device or file names.
    if not _ZONE.fullmatch(zone_name) or zone_name not in _known_zones():
        return "Error: unknown time zone"
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return "Error: unknown time zone"
    now = clock.now().astimezone(zone)
    offset = now.utcoffset() or timedelta(0)
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    hours, rest = divmod(abs(minutes), 60)
    return f"{now:%Y-%m-%d %H:%M} ({now:%A}), UTC{sign}{hours:02d}:{rest:02d}, {zone_name}"


def _calculator(context: ToolContext, arguments: Expression) -> str:
    return calculate(arguments.expression)


def _current_time(context: ToolContext, arguments: TimeZone) -> str:
    return current_time(arguments.timezone)


TOOLS = (
    ToolSpec(
        name="calculator",
        description=(
            "Calculates an arithmetic expression. Use it for any arithmetic instead of working "
            "it out yourself. Supports + - * / % ^, parentheses, sqrt, abs and round(x, digits). "
            "Results have at most 12 significant digits; round() rounds halves to even; % keeps "
            "the sign of the left number."
        ),
        arguments=Expression,
        risk=LOW,
        timeout_seconds=2,
        max_output_chars=200,
        handler=_calculator,
    ),
    ToolSpec(
        name="current_time",
        description=(
            "Gives the current date, time and weekday in a time zone. Use it whenever the answer "
            "depends on today's date or the current time."
        ),
        arguments=TimeZone,
        risk=LOW,
        timeout_seconds=2,
        max_output_chars=200,
        handler=_current_time,
    ),
)
