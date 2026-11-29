"""Made-up tools for tests. The real registry has none, and these never reach it.

Each handler records what it was given, so tests can check that only validated arguments and the
server's own context arrive.
"""

import threading
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict

from app.modules.tools.registry import LOW, SENSITIVE, ToolContext, ToolSpec

STRICT = ConfigDict(extra="forbid", strict=True)
BOOM = "SECRET-boom-detail"


class Text(BaseModel):
    model_config = STRICT
    text: str


class Nothing(BaseModel):
    model_config = STRICT


class FakeTools:
    def __init__(self) -> None:
        self.runs: list[tuple[str, ToolContext, BaseModel]] = []
        self.cancelled = threading.Event()  # set when the slow tool saw its cancel
        self.started = threading.Event()  # set when the slow tool began
        self.slow_seconds = 30.0

    def tools(self) -> MappingProxyType:
        specs = [
            self._spec("echo", "Repeats the text it is given.", Text, LOW, self._echo),
            self._spec("other", "Another harmless tool.", Nothing, LOW, lambda c, a: "other"),
            self._spec("slow", "Waits until it is cancelled.", Nothing, LOW, self._slow),
            self._spec("big", "Returns too much.", Nothing, LOW, lambda c, a: "x" * 101),
            self._spec("boom", "Always fails.", Nothing, LOW, self._boom),
            self._spec("danger", "Would change something.", Text, SENSITIVE, self._danger),
        ]
        return MappingProxyType({spec.name: spec for spec in specs})

    def names(self) -> list[str]:
        return [name for name, _, _ in self.runs]

    def _spec(self, name, description, arguments, risk, handler) -> ToolSpec:
        def recorded(context: ToolContext, values: BaseModel) -> str:
            self.runs.append((name, context, values))
            return handler(context, values)

        if risk != SENSITIVE:
            return ToolSpec(name, description, arguments, risk, 10, 100, recorded)
        return ToolSpec(
            name,
            description,
            arguments,
            risk,
            10,
            100,
            recorded,
            summary=lambda values: f"Change something: {values.text}",
            precheck=lambda context, values: "Error: refused" if values.text == "refuse" else None,
        )

    @staticmethod
    def _echo(context: ToolContext, values: Text) -> str:
        return f"echo: {values.text}"

    def _slow(self, context: ToolContext, values: Nothing) -> str:
        self.started.set()
        if context.cancel.wait(self.slow_seconds):
            self.cancelled.set()
        return "slow done"

    @staticmethod
    def _danger(context: ToolContext, values: Text) -> str:
        return f"changed: {values.text}"

    @staticmethod
    def _boom(context: ToolContext, values: Nothing) -> str:
        raise RuntimeError(BOOM)
