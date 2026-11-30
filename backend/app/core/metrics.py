"""Basic in-process metrics: request and error counts, and model call latency.

Per process, reset on restart, read at the internal metrics endpoint. Labels are route templates,
methods, status classes and call purposes only: never ids, text or people.
"""

import threading
from collections import Counter
from dataclasses import dataclass

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Any other method a client sends is "OTHER": labels must never grow without limit.
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


@dataclass
class Latency:
    count: int = 0
    failed: int = 0
    total_ms: int = 0
    max_ms: int = 0


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: Counter[tuple[str, str, str]] = Counter()
        self.errors = 0
        self.model: dict[str, Latency] = {}

    def request(self, method: str, route: str, status: int) -> None:
        method = method if method in METHODS else "OTHER"
        with self._lock:
            self.requests[(method, route, f"{status // 100}xx")] += 1
            if status >= 500:
                self.errors += 1

    def model_call(self, purpose: str, seconds: float, failed: bool) -> None:
        """``failed``: the call went wrong; a call the reader stopped is not a failure."""
        milliseconds = max(0, int(seconds * 1000))
        with self._lock:
            latency = self.model.setdefault(purpose, Latency())
            latency.count += 1
            latency.failed += failed
            latency.total_ms += milliseconds
            latency.max_ms = max(latency.max_ms, milliseconds)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "requests": [
                    {"method": m, "route": r, "status": s, "count": n}
                    for (m, r, s), n in sorted(self.requests.items())
                ],
                "errors": self.errors,
                "model_calls": {
                    purpose: vars(value).copy() for purpose, value in self.model.items()
                },
            }

    def reset(self) -> None:
        with self._lock:
            self.requests.clear()
            self.errors = 0
            self.model.clear()


METRICS = Metrics()


class MetricsMiddleware:
    """Counts every HTTP response by its route template, and an unhandled error as a 500."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500

        async def watch(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except BaseException:
            status = 500  # also when it broke after the response had started (a stream)
            raise
        finally:
            route = scope.get("route")
            # 405: the path exists but not for this method; counted as unmatched.
            template = (status != 405 and getattr(route, "path", None)) or "unmatched"
            # A route of an included router knows its path without the app's /api prefix.
            if scope.get("path", "").startswith("/api/") and template.startswith("/"):
                template = template if template.startswith("/api/") else f"/api{template}"
            METRICS.request(scope.get("method", "?"), template, status)
