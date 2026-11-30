"""Runs one validated tool call on its own thread, so that waiting for it can be cut short.

The handler gets a cancel event, set when the time is up or the person stops: it must end soon
after. A handler that does not is left behind and logged by name only. Nothing it raises or returns
reaches a log line: failures are reported by exception type, results never.
"""

import contextvars
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.core.errors import AppError
from app.modules.tools.registry import ToolContext, ToolSpec
from app.modules.tools.validation import FAILED, OUTPUT_TOO_LARGE, TIMEOUT

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Outcome:
    output: str | None = field(default=None, repr=False)  # untrusted text for the model
    code: str | None = None  # an error code when there is no output


def run_tool(
    tool: ToolSpec,
    arguments: BaseModel,
    context: ToolContext,
    seconds: float,
    check_every: float,
    interrupted: Callable[[], AppError | None],
) -> Outcome:
    """The tool's output, or why there is none. Raises what ``interrupted`` returns, after
    cancelling the tool."""
    result: dict[str, object] = {}
    done = threading.Event()

    def work() -> None:
        try:
            result["output"] = tool.handler(context, arguments)
        except Exception as error:  # noqa: BLE001 - reported by type only
            result["error"] = type(error).__name__
        finally:
            done.set()

    threading.Thread(
        target=contextvars.copy_context().run, args=(work,), name=f"tool-{tool.name}", daemon=True
    ).start()
    end = time.monotonic() + seconds
    while not done.wait(max(0.0, min(check_every, end - time.monotonic()))):
        if time.monotonic() >= end:
            context.cancel.set()
            _left_behind(tool, done)
            return Outcome(code=TIMEOUT)
        failure = interrupted()
        if failure is not None:
            context.cancel.set()
            _left_behind(tool, done)
            raise failure
    if "error" in result:
        logger.warning("tool %s failed (%s)", tool.name, result["error"])
        return Outcome(code=FAILED)
    output = result.get("output")
    if not isinstance(output, str):
        return Outcome(code=FAILED)
    if len(output) > tool.max_output_chars:
        return Outcome(code=OUTPUT_TOO_LARGE)
    return Outcome(output=output)


def _left_behind(tool: ToolSpec, done: threading.Event) -> None:
    if not done.wait(1.0):
        logger.warning("tool %s outlived its run", tool.name)
