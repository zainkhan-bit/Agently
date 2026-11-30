"""Logging setup. Libraries that see private text must not log, whatever LOG_LEVEL is."""

import json
import logging
from datetime import UTC, datetime

from app.core.request_id import request_id_var

# httpx logs URLs at INFO, httpcore logs response headers at DEBUG.
SILENT = ("httpx", "httpcore", "hpack", "h11", "h2")
# SQLAlchemy logs whole result rows at DEBUG, and hide_parameters does not cover those.
QUIET = ("sqlalchemy", "psycopg")


def silence_http_libraries() -> None:
    for name in SILENT:
        logger = logging.getLogger(name)
        logger.setLevel(logging.CRITICAL + 1)  # children inherit it
        logger.propagate = False
        if not logger.handlers:
            logger.addHandler(logging.NullHandler())


def quiet_database_libraries() -> None:
    for name in [*QUIET, *logging.root.manager.loggerDict]:
        if name.split(".")[0] in QUIET:  # children too: one may have a level of its own
            logging.getLogger(name).setLevel(logging.WARNING)


class RequestIdFilter(logging.Filter):
    """Puts the request id on every record, whichever thread logs it."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line. An exception is named by its class only: its message and
    traceback may hold private text."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", request_id_var.get()),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = record.exc_info[0].__name__
        return json.dumps(entry, ensure_ascii=False)


TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
# The server's own loggers keep handlers of their own that would print whole tracebacks.
SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class TextFormatter(logging.Formatter):
    """Plain lines for reading locally, with exceptions named by class only, as in JSON."""

    def formatException(self, ei) -> str:  # noqa: N802 - logging's name
        return f"exception: {ei[0].__name__}" if ei and ei[0] is not None else ""

    def formatStack(self, stack_info: str) -> str:  # noqa: N802 - logging's name
        return ""


def configure_logging(level: str, log_format: str = "json") -> None:
    logging.basicConfig(level=level)
    for name in SERVER_LOGGERS:  # through the root handler, formatted like every other line
        server = logging.getLogger(name)
        server.handlers.clear()
        server.propagate = True
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())
        if log_format == "json":
            handler.setFormatter(JsonFormatter())
        else:
            handler.setFormatter(TextFormatter(TEXT_FORMAT))
    silence_http_libraries()
    quiet_database_libraries()
