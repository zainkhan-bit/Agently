"""The workspace usage summary: owners see the workspace by agent and by member, members only
their own use. Counts, tokens and estimated costs only."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core import clock
from app.models import UsageRecord
from tests.test_agents_api import create, s
from tests.test_conversations import c

pytestmark = pytest.mark.db


def add(session, c, user_id, *, agent=None, purpose="chat", tokens=(10, 5), cost=7, when=None):
    session.add(
        UsageRecord(
            id=uuid.uuid4(),
            workspace_id=uuid.UUID(c.workspace),
            workspace_ref=uuid.UUID(c.workspace),
            user_id=uuid.UUID(user_id),
            user_ref=uuid.UUID(user_id),
            agent_id=agent,
            purpose=purpose,
            provider="mock",
            model="mock",
            status="succeeded" if tokens else "failed",
            input_tokens=tokens[0] if tokens else None,
            output_tokens=tokens[1] if tokens else None,
            cost_nano_usd=cost if tokens else None,
            created_at=when or clock.now(),
        )
    )
    session.commit()


def usage(client, c, **query):
    response = client.get(f"/api/workspaces/{c.workspace}/usage", params=query)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def u(c, db_session):
    add(db_session, c, c.member_id, agent=c.agent)
    add(db_session, c, c.member_id, agent=c.agent, tokens=None)  # failed: tokens unknown
    add(db_session, c, c.owner_id, agent=c.agent, tokens=(100, 50), cost=70)
    add(db_session, c, c.member_id, purpose="builder", tokens=(1, 1), cost=1)
    return c


def test_owners_see_the_workspace_by_agent_and_by_member(u) -> None:
    body = usage(u.owner, u)
    assert body["scope"] == "workspace"
    assert body["month"] == clock.now().astimezone(UTC).strftime("%Y-%m")
    assert body["totals"] == {
        "calls": 4,
        "input_tokens": 111,
        "output_tokens": 56,
        "cost_nano_usd": 78,
        "unknown_calls": 1,
    }
    kinds = sorted(x["kind"] for x in body["by_agent"])
    assert kinds == ["agent", "builder"]
    agent = next(x for x in body["by_agent"] if x["kind"] == "agent")
    assert (agent["agent_id"], agent["totals"]["calls"]) == (str(u.agent), 3)
    assert agent["name"]
    members = {x["email"]: x["totals"] for x in body["by_member"]}
    assert set(members) == {"owner@example.com", "member@example.com"}
    assert members["member@example.com"]["calls"] == 3
    assert members["member@example.com"]["unknown_calls"] == 1
    assert members["owner@example.com"]["cost_nano_usd"] == 70


def test_members_see_only_their_own_use(u) -> None:
    body = usage(u.member, u)
    assert body["scope"] == "own" and body["by_member"] is None
    assert body["totals"]["calls"] == 3
    assert body["totals"]["cost_nano_usd"] == 8
    assert "owner@example.com" not in str(body)


def test_another_month_is_its_own(u, db_session) -> None:
    last = clock.now().astimezone(UTC).replace(day=1) - timedelta(days=1)
    add(db_session, u, u.member_id, agent=u.agent, when=last)
    month = last.strftime("%Y-%m")
    body = usage(u.member, u, month=month)
    assert (body["month"], body["totals"]["calls"]) == (month, 1)
    assert usage(u.member, u)["totals"]["calls"] == 3


@pytest.mark.parametrize("month", ["2026-13", "26-11", "2026-1", "1999-01", "2026-11-01", "x"])
def test_a_month_that_is_not_one_is_refused(u, month) -> None:
    response = u.owner.get(f"/api/workspaces/{u.workspace}/usage", params={"month": month})
    assert response.status_code == 422


def test_month_bounds_wrap_the_year() -> None:
    from app.modules.usage.service import month_bounds

    assert month_bounds("2026-12")[1:] == (
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2027, 1, 1, tzinfo=UTC),
    )


def test_deleted_agents_and_former_members_are_grouped_without_names(u) -> None:
    assert u.owner.delete(u.agent_url).status_code == 204
    workspace = f"/api/workspaces/{u.workspace}"
    assert u.owner.delete(f"{workspace}/members/{u.member_id}").status_code == 204
    body = usage(u.owner, u)
    assert body["totals"]["calls"] == 4  # nothing was lost
    deleted = next(x for x in body["by_agent"] if x["kind"] == "deleted")
    assert (deleted["agent_id"], deleted["name"], deleted["totals"]["calls"]) == (None, None, 3)
    former = next(x for x in body["by_member"] if x["user_id"] is None)
    assert (former["email"], former["totals"]["calls"]) == (None, 3)
    assert "member@example.com" not in str(body)


def test_another_workspaces_use_is_never_counted(u, db_session) -> None:
    other = u.owner.post("/api/workspaces", json={"name": "Other"}).json()["id"]
    db_session.add(
        UsageRecord(
            id=uuid.uuid4(),
            workspace_id=uuid.UUID(other),
            workspace_ref=uuid.UUID(other),
            user_id=uuid.UUID(u.owner_id),
            user_ref=uuid.UUID(u.owner_id),
            purpose="builder",
            provider="mock",
            model="mock",
            status="succeeded",
            input_tokens=1,
            output_tokens=1,
            cost_nano_usd=1000,
            created_at=clock.now(),
        )
    )
    db_session.commit()
    assert usage(u.owner, u)["totals"]["calls"] == 4
    other_body = u.owner.get(f"/api/workspaces/{other}/usage").json()
    assert other_body["totals"]["calls"] == 1


def test_an_empty_month_is_zero(c) -> None:
    body = usage(c.member, c)
    assert body["totals"] == {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_nano_usd": 0,
        "unknown_calls": 0,
    }
    assert body["by_agent"] == []
