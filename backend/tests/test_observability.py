"""Reliability and observability: JSON logs with the request id, the worker heartbeat in readiness,
internal metrics behind a token, and a worker that stops between jobs."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import contextvars
import io
import json
import logging
import threading
from datetime import timedelta

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from app import worker
from app.core import clock, database
from app.core.logs import JsonFormatter, RequestIdFilter, configure_logging
from app.core.metrics import METRICS, Metrics
from app.core.request_id import request_id_var
from app.models import WorkerHeartbeat
from app.modules import health
from app.modules.operations import service as operations
from app.modules.tools.registry import LOW, ToolContext, ToolSpec
from app.modules.tools.runner import run_tool
from tests.auth_helpers import ORIGIN
from tests.test_agents_api import s
from tests.test_conversations import c
from tests.test_runtime import send
from tests.test_runtime_approvals import Borrowed

SECRET = "Private words in an exception"
TOKEN = "t" * 40


def json_lines(handler_stream: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in handler_stream.getvalue().splitlines() if line]


@pytest.fixture
def captured():
    """A JSON handler on the root logger, as configure_logging sets it up."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    level = root.level
    root.setLevel(logging.INFO)
    yield stream
    root.removeHandler(handler)
    root.setLevel(level)


def test_a_log_line_is_one_json_object_with_the_request_id(captured) -> None:
    token = request_id_var.set("req-123")
    try:
        logging.getLogger("app.test").warning("something %s", "happened")
    finally:
        request_id_var.reset(token)
    logging.getLogger("app.test").warning("outside")
    first, second = json_lines(captured)
    assert set(first) == {"time", "level", "logger", "message", "request_id"}
    assert (first["level"], first["logger"], first["message"]) == (
        "WARNING",
        "app.test",
        "something happened",
    )
    assert (first["request_id"], second["request_id"]) == ("req-123", "-")


def test_an_exception_is_logged_by_its_class_only(captured) -> None:
    try:
        raise ValueError(SECRET)
    except ValueError:
        logging.getLogger("app.test").exception("failed")
    (line,) = json_lines(captured)
    assert line["exception"] == "ValueError"
    assert SECRET not in captured.getvalue()


def test_every_line_of_a_request_has_its_id(api, captured) -> None:
    response = api.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "wrong password here"},
        headers={"X-Request-ID": "trace-me-1"},
    )
    assert response.headers["X-Request-ID"] == "trace-me-1"
    lines = [line for line in json_lines(captured) if line["logger"].startswith("app.")]
    assert lines and all(line["request_id"] == "trace-me-1" for line in lines)
    assert "wrong password here" not in captured.getvalue()


def test_a_tool_thread_keeps_the_request_id() -> None:
    class Nothing(BaseModel):
        pass

    seen = []
    tool = ToolSpec(
        name="look",
        description="Looks.",
        arguments=Nothing,
        risk=LOW,
        timeout_seconds=5,
        max_output_chars=100,
        handler=lambda context, values: seen.append(request_id_var.get()) or "ok",
        summary=lambda values: "look",
    )
    context = ToolContext(
        workspace_id=None,
        user_id=None,
        agent_id=None,
        agent_version=1,
        conversation_id=None,
        cancel=threading.Event(),
        deadline=float("inf"),
    )
    token = request_id_var.set("req-tool")
    try:
        run_tool(tool, Nothing(), context, 5, 0.1, lambda: None)
    finally:
        request_id_var.reset(token)
    assert seen == ["req-tool"]


def test_text_logs_can_still_be_chosen(monkeypatch) -> None:
    root = logging.getLogger()
    handlers = list(root.handlers)
    stream = io.StringIO()
    root.handlers = [logging.StreamHandler(stream)]
    try:
        configure_logging("INFO", "text")
        logging.getLogger("app.test").info("plain line")
        configure_logging("INFO", "json")
        logging.getLogger("app.test").info("json line")
    finally:
        root.handlers = handlers
    plain, last = stream.getvalue().splitlines()
    assert plain.endswith("app.test [-] plain line")
    assert json.loads(last)["message"] == "json line"


# The worker heartbeat


@pytest.mark.db
def test_a_heartbeat_is_kept_fresh_and_removed_on_a_clean_stop(db_session) -> None:
    assert operations.worker_status(db_session) == "none"
    operations.beat(db_session, "w1")
    first = db_session.get(WorkerHeartbeat, "w1").beat_at
    assert operations.worker_status(db_session) == "ok"
    operations.beat(db_session, "w1")
    assert db_session.get(WorkerHeartbeat, "w1", populate_existing=True).beat_at >= first
    operations.goodbye(db_session, "w1")
    assert operations.worker_status(db_session) == "none"


@pytest.mark.db
def test_a_silent_worker_is_stale_and_a_long_dead_one_is_forgotten(db_session) -> None:
    now = clock.now()
    db_session.add(
        WorkerHeartbeat(worker_id="old", started_at=now, beat_at=now - timedelta(minutes=3))
    )
    db_session.add(
        WorkerHeartbeat(worker_id="dead", started_at=now, beat_at=now - timedelta(days=2))
    )
    db_session.commit()
    assert operations.worker_status(db_session) == "stale"
    operations.beat(db_session, "new")
    names = set(db_session.scalars(select(WorkerHeartbeat.worker_id)))
    assert names == {"old", "new"}


@pytest.mark.db
def test_readiness_reports_the_worker(db_session, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(database, "check_database", lambda: "ok")
    monkeypatch.setattr(database, "get_session_factory", lambda: lambda: Borrowed(db_session))
    client = TestClient(create_app())
    assert client.get("/api/health/ready").json()["checks"]["worker"] == "none"
    operations.beat(db_session, "w1")
    body = client.get("/api/health/ready").json()
    assert (body["status"], body["checks"]["worker"]) == ("ready", "ok")


def test_readiness_survives_an_unreadable_heartbeat(monkeypatch) -> None:
    def broken():
        raise RuntimeError("no table")

    monkeypatch.setattr(database, "get_session_factory", lambda: broken)
    assert health._worker() == "unknown"


def test_the_worker_stops_between_jobs_and_says_goodbye(monkeypatch) -> None:
    calls = []
    stopping = threading.Event()

    def job(db=None) -> bool:
        calls.append("job")
        stopping.set()  # asked to stop while a job runs: that job still finishes
        calls.append("job done")
        return True

    monkeypatch.setattr(worker, "beat", lambda worker_id: calls.append(f"beat {worker_id}"))
    monkeypatch.setattr(worker, "goodbye", lambda worker_id: calls.append(f"goodbye {worker_id}"))
    monkeypatch.setattr(worker, "sweep", lambda: calls.append("sweep"))
    monkeypatch.setattr(worker, "run_once", job)
    worker.serve(stopping, "w1")
    assert calls == ["beat w1", "sweep", "job", "job done", "goodbye w1"]


def test_an_idle_worker_stops_at_once(monkeypatch) -> None:
    stopping = threading.Event()
    monkeypatch.setattr(worker, "beat", lambda worker_id: None)
    monkeypatch.setattr(worker, "goodbye", lambda worker_id: None)
    monkeypatch.setattr(worker, "sweep", lambda: None)
    monkeypatch.setattr(worker, "run_once", lambda db=None: False)
    monkeypatch.setattr(worker, "IDLE_SECONDS", 30.0)
    threading.Timer(0.2, stopping.set).start()
    done = threading.Event()
    thread = threading.Thread(target=lambda: (worker.serve(stopping, "w1"), done.set()))
    thread.start()
    assert done.wait(5)  # not after the 30-second idle wait


# Metrics


def metrics(client, token: str | None = TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get("/api/internal/metrics", headers=headers)


@pytest.mark.db
def test_without_a_token_the_metrics_do_not_exist(api, configure) -> None:
    assert metrics(api).status_code == 404
    configure(metrics_token=TOKEN)
    assert metrics(api, None).status_code == 404
    assert metrics(api, "wrong" * 8).status_code == 404
    assert metrics(api, TOKEN).status_code == 200


@pytest.mark.db
def test_metrics_count_requests_errors_model_calls_and_jobs(c, configure) -> None:
    configure(metrics_token=TOKEN)
    METRICS.reset()
    assert send(c, "Hello").status_code == 201
    c.member.get(f"{c.one}/messages")
    body = metrics(c.member).json()
    routes = {(r["method"], r["route"], r["status"]) for r in body["requests"]}
    template = "/api/workspaces/{workspace_id}/agents/{agent_id}/conversations/{conversation_id}"
    assert ("POST", f"{template}/messages", "2xx") in routes
    assert ("GET", f"{template}/messages", "2xx") in routes
    assert str(c.chat_id) not in json.dumps(body) and c.workspace not in json.dumps(body)
    assert body["model_calls"]["chat"]["count"] == 1
    assert body["model_calls"]["chat"]["failed"] == 0
    assert isinstance(body["jobs"], dict) and body["worker"] == "none"
    assert "Hello" not in json.dumps(body)


def test_metrics_count_server_errors_and_failed_calls() -> None:
    metrics_ = Metrics()
    metrics_.request("GET", "/api/x", 500)
    metrics_.request("GET", "/api/x", 404)
    metrics_.model_call("chat", 1.5, True)  # failed
    metrics_.model_call("chat", 0.5, False)
    snap = metrics_.snapshot()
    assert snap["errors"] == 1
    assert snap["model_calls"]["chat"] == {
        "count": 2,
        "failed": 1,
        "total_ms": 2000,
        "max_ms": 1500,
    }
    assert {(r["status"], r["count"]) for r in snap["requests"]} == {("5xx", 1), ("4xx", 1)}


def test_an_unhandled_error_is_counted_as_a_500(configure) -> None:
    from fastapi import APIRouter
    from fastapi.testclient import TestClient

    from app.main import create_app

    configure()
    app = create_app()
    boom = APIRouter()

    @boom.get("/api/boom")
    def explode() -> None:
        raise RuntimeError(SECRET)

    app.include_router(boom)
    METRICS.reset()
    response = TestClient(app, raise_server_exceptions=False).get("/api/boom")
    assert response.status_code == 500
    assert METRICS.snapshot()["errors"] == 1


def test_the_servers_own_loggers_are_json_and_name_exceptions_only(captured) -> None:
    server = logging.getLogger("uvicorn.error")
    server.addHandler(logging.StreamHandler(io.StringIO()))  # as uvicorn sets it up
    server.propagate = False
    root = logging.getLogger()
    handlers = list(root.handlers)
    try:
        configure_logging("INFO", "json")
        try:
            raise ValueError(SECRET)
        except ValueError:
            server.exception("Exception in ASGI application")
    finally:
        root.handlers = handlers
    assert server.handlers == [] and server.propagate
    (line,) = [x for x in json_lines(captured) if x["logger"] == "uvicorn.error"]
    assert line["exception"] == "ValueError"
    assert SECRET not in captured.getvalue()


def test_text_logs_name_exceptions_only() -> None:
    from app.core.logs import TEXT_FORMAT, TextFormatter

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(TextFormatter(TEXT_FORMAT))
    log = logging.getLogger("app.text-test")
    log.addHandler(handler)
    log.propagate = False
    try:
        raise ValueError(SECRET)
    except ValueError:
        log.exception("failed")
    finally:
        log.removeHandler(handler)
    assert "exception: ValueError" in stream.getvalue()
    assert SECRET not in stream.getvalue() and "Traceback" not in stream.getvalue()


def test_metric_labels_cannot_grow_with_made_up_methods() -> None:
    metrics_ = Metrics()
    for number in range(50):
        metrics_.request(f"AAAA{number}", "/api/health", 405)
    assert [(r["method"], r["count"]) for r in metrics_.snapshot()["requests"]] == [("OTHER", 50)]


@pytest.mark.db
def test_a_wrong_method_is_counted_as_unmatched(api) -> None:
    METRICS.reset()
    assert api.request("PURGE", "/api/health").status_code == 405
    (row,) = METRICS.snapshot()["requests"]
    assert (row["method"], row["route"]) == ("OTHER", "unmatched")


@pytest.mark.db
def test_a_call_the_reader_stopped_is_not_a_failure(c, db_session) -> None:
    import uuid

    from app.modules.runtime.service import AnswerStoppedError
    from app.modules.usage import service as usage

    METRICS.reset()
    caller = usage.Caller(uuid.UUID(c.workspace), uuid.UUID(c.member_id))
    usage.record(db_session, caller, "chat", None, AnswerStoppedError(), seconds=0.1)
    usage.record(db_session, caller, "chat", None, RuntimeError(), seconds=0.1)
    assert METRICS.snapshot()["model_calls"]["chat"] == {
        "count": 2,
        "failed": 1,
        "total_ms": 200,
        "max_ms": 100,
    }


@pytest.mark.db
def test_the_refused_metrics_look_like_a_path_that_does_not_exist(api, configure) -> None:
    configure(metrics_token=TOKEN)
    unknown = api.get("/api/internal/nothing-here")
    refused = metrics(api, "wrong" * 8)
    strip = lambda r: {k: v for k, v in r.json()["error"].items() if k != "request_id"}  # noqa: E731
    assert (refused.status_code, strip(refused)) == (unknown.status_code, strip(unknown))
    schema = api.get("/api/openapi.json").json()
    assert "/api/internal/metrics" not in schema["paths"]


def test_refused_metrics_open_no_database_session(monkeypatch, configure) -> None:
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.main import create_app

    configure(metrics_token=TOKEN)
    app = create_app()

    def no_session():
        raise AssertionError("a session was opened")

    app.dependency_overrides[get_db] = no_session
    assert TestClient(app).get("/api/internal/metrics").status_code == 404


def test_a_failed_beat_does_not_stop_the_jobs(monkeypatch) -> None:
    calls = []
    stopping = threading.Event()

    def broken(worker_id):
        raise RuntimeError("no table")

    def job(db=None) -> bool:
        calls.append("job")
        stopping.set()
        return True

    monkeypatch.setattr(worker, "beat", broken)
    monkeypatch.setattr(worker, "goodbye", lambda worker_id: None)
    monkeypatch.setattr(worker, "sweep", lambda: None)
    monkeypatch.setattr(worker, "run_once", job)
    worker.serve(stopping, "w1")
    assert calls == ["job"]


def test_the_extraction_child_gets_no_stop_meant_for_the_worker() -> None:
    import subprocess
    import sys

    from app.modules.knowledge import processing

    if sys.platform == "win32":
        assert processing._OWN_GROUP == {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        assert processing._OWN_GROUP == {"start_new_session": True}
