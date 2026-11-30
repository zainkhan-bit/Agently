"""Activity history: each person sees their own runs, without any text; owners see counts for the
workspace and never anyone's runs. Paginated."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid
from datetime import UTC, timedelta

import pytest
from sqlalchemy import select, update

from app.core import clock
from app.models import Execution
from tests.test_agents_api import s
from tests.test_conversations import c, start
from tests.test_runtime import send
from tests.test_runtime_approvals import ASK, a, asks, decide, go_on
from tests.test_runtime_tools import t

pytestmark = pytest.mark.db

SECRET = "Private words nobody else may read"


def runs(client, c, **query):
    response = client.get(f"/api/workspaces/{c.workspace}/activity", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def summary(client, c, **query):
    return client.get(f"/api/workspaces/{c.workspace}/activity/summary", params=query)


def test_a_person_sees_their_own_run_without_any_text(c, db_session) -> None:
    assert send(c, SECRET).status_code == 201
    page = runs(c.member, c)
    (run,) = page["items"]
    assert page["next_before"] is None
    assert (run["status"], run["agent_id"], run["agent_version"]) == ("succeeded", str(c.agent), 1)
    assert run["agent_name"] and run["duration_ms"] >= 0 and run["finished_at"]
    assert (run["model_calls"], run["cost_nano_usd"], run["tools_used"]) == (1, 0, [])
    assert set(run) == {
        "id",
        "agent_id",
        "agent_name",
        "agent_version",
        "status",
        "error_code",
        "started_at",
        "finished_at",
        "duration_ms",
        "tools_used",
        "model_calls",
        "cost_nano_usd",
    }
    body = c.member.get(f"/api/workspaces/{c.workspace}/activity").text
    assert SECRET not in body and "Sample answer" not in body


def test_nobody_else_sees_a_persons_runs_owners_included(c) -> None:
    assert send(c, SECRET).status_code == 201
    assert runs(c.owner, c)["items"] == []
    owners = start(c.owner, c.chats)
    assert send(c, "Mine", one=f"{c.chats}/{owners['id']}", client=c.owner).status_code == 201
    (own,) = runs(c.owner, c)["items"]
    (theirs,) = runs(c.member, c)["items"]
    assert own["id"] != theirs["id"]
    assert str(c.chat_id) not in str(runs(c.owner, c))


def test_tools_used_and_the_calls_cost_are_shown(t) -> None:
    assert send(t, '[[tool:echo {"text": "a"}]]').status_code == 201
    (run,) = runs(t.member, t)["items"]
    assert (run["tools_used"], run["model_calls"]) == (["echo"], 2)


def test_failed_and_stopped_runs_are_never_shown_as_succeeded(c, configure) -> None:
    configure(mock_provider_scenario="timeout")
    send(c, "Hello")
    configure(mock_provider_scenario="unavailable")
    send(c, "Hello again")
    items = runs(c.member, c)["items"]
    assert [(r["status"], r["error_code"]) for r in items] == [
        ("failed", "provider_unavailable"),
        ("timed_out", "provider_timeout"),
    ]
    assert all(r["cost_nano_usd"] is None for r in items)  # tokens unknown: cost unknown


def test_a_run_waiting_for_approval_says_so(a) -> None:
    send(a, ASK)
    (run,) = runs(a.member, a)["items"]
    assert (run["status"], run["finished_at"]) == ("waiting_approval", None)


def test_pages_go_back_in_time_without_gaps_or_repeats(c, db_session) -> None:
    for number in range(5):
        assert send(c, f"Message {number}").status_code == 201
    first = runs(c.member, c)
    assert len(first["items"]) == 5 and first["next_before"] is None
    from app.modules.activity import service

    rows, cursor = service.own_runs(db_session, _context(db_session, c), None, limit=2)
    seen = [run.id for run in rows]
    while cursor is not None:
        rows, cursor = service.own_runs(db_session, _context(db_session, c), cursor, limit=2)
        seen += [run.id for run in rows]
    assert seen == [uuid.UUID(r["id"]) for r in first["items"]]
    assert len(set(seen)) == 5


def _context(session, c):
    from tests.test_conversations import context

    return context(session, c.workspace, c.member_id)


def test_a_cursor_from_someone_else_is_refused(c) -> None:
    assert send(c, SECRET).status_code == 201
    (run,) = runs(c.member, c)["items"]
    response = c.owner.get(f"/api/workspaces/{c.workspace}/activity", params={"before": run["id"]})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_cursor"
    unknown = c.member.get(
        f"/api/workspaces/{c.workspace}/activity", params={"before": str(uuid.uuid4())}
    )
    assert unknown.status_code == 422


def test_owners_see_workspace_counts_only(c, configure) -> None:
    assert send(c, SECRET).status_code == 201
    configure(mock_provider_scenario="unavailable")
    send(c, "Hello again")
    response = summary(c.owner, c)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["runs"], body["people"], body["agents"]) == (2, 1, 1)
    assert body["by_status"]["succeeded"] == 1 and body["by_status"]["failed"] == 1
    assert set(body) == {"month", "runs", "by_status", "people", "agents"}
    assert str(c.chat_id) not in response.text and SECRET not in response.text


def test_members_cannot_read_workspace_counts(c) -> None:
    response = summary(c.member, c)
    assert response.status_code == 403


def test_counts_are_per_month(c, db_session) -> None:
    assert send(c, SECRET).status_code == 201
    last = clock.now().astimezone(UTC).replace(day=1) - timedelta(days=1)
    db_session.execute(update(Execution).values(started_at=last))
    db_session.commit()
    assert summary(c.owner, c).json()["runs"] == 0
    assert summary(c.owner, c, month=last.strftime("%Y-%m")).json()["runs"] == 1
    assert summary(c.owner, c, month="2026-13").status_code == 422
