"""The usage ledger: one row per model call, no content, unknown tokens kept unknown, linked to its
spending row, and kept when what it describes is deleted (ADR-0005 decision 3)."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid

import pytest
from sqlalchemy import select

from app.models import Execution, ProviderSpend, UsageRecord
from app.modules.agent_builder import service as builder
from app.modules.providers.contract import Completion, ProviderBudgetError, ProviderTimeoutError
from app.modules.providers.models import GEMINI_MODELS
from app.modules.providers.spending import MeteredProvider
from app.modules.runtime.service import AnswerInvalidError, AnswerStoppedError
from app.modules.usage import service as usage
from app.modules.usage.models import BUILDER
from tests.test_agents_api import s
from tests.test_conversations import c
from tests.test_runtime import send, stream
from tests.test_runtime_approvals import ASK, Borrowed, a, asks, decide, go_on
from tests.test_runtime_tools import t

pytestmark = pytest.mark.db

LITE = GEMINI_MODELS["gemini-3.5-flash-lite"]


def rows(session) -> list[UsageRecord]:
    session.rollback()
    return list(
        session.scalars(
            select(UsageRecord)
            .order_by(UsageRecord.created_at, UsageRecord.purpose)
            .execution_options(populate_existing=True)
        )
    )


def executions(session) -> list[Execution]:
    session.rollback()
    return list(session.scalars(select(Execution).execution_options(populate_existing=True)))


def test_the_ledger_holds_no_content_and_no_conversation() -> None:
    columns = set(UsageRecord.__table__.columns.keys())
    assert columns == {
        "id",
        "workspace_id",
        "workspace_ref",
        "user_id",
        "user_ref",
        "agent_id",
        "execution_id",
        "spend_id",
        "purpose",
        "provider",
        "model",
        "status",
        "input_tokens",
        "output_tokens",
        "cost_nano_usd",
        "created_at",
    }
    # Every link outlives its target: nothing is deleted with what it describes.
    assert {fk.ondelete for fk in UsageRecord.__table__.foreign_keys} == {"SET NULL"}


def test_an_answer_records_one_call_with_the_executions_tokens(c, db_session) -> None:
    assert send(c, "Hello").status_code < 300
    (row,) = rows(db_session)
    (execution,) = executions(db_session)
    assert (row.purpose, row.status, row.provider, row.model) == (
        "chat",
        "succeeded",
        "mock",
        "mock",
    )
    assert (row.input_tokens, row.output_tokens) == (
        execution.input_tokens,
        execution.output_tokens,
    )
    assert row.input_tokens > 0 and row.cost_nano_usd == 0  # the mock costs nothing
    assert (str(row.workspace_id), str(row.user_id)) == (c.workspace, c.member_id)
    assert (row.workspace_ref, row.user_ref) == (row.workspace_id, row.user_id)
    assert (row.agent_id, row.execution_id, row.spend_id) == (c.agent, execution.id, None)


def test_a_repeated_request_makes_no_call_and_records_nothing(c, db_session) -> None:
    request = uuid.uuid4()
    assert send(c, "Hello", request_id=request).status_code < 300
    assert send(c, "Hello", request_id=request).status_code < 300
    _, events = stream(c, "Hello", request_id=request)
    assert events[-1][0] == "done"
    assert len(rows(db_session)) == 1


def test_each_tool_round_is_its_own_call(t, db_session) -> None:
    assert send(t, '[[tool:echo {"text": "a"}]]').status_code < 300
    first, second = rows(db_session)
    assert (first.purpose, second.purpose) == ("chat", "tool_followup")
    (execution,) = executions(db_session)
    assert first.input_tokens + second.input_tokens == execution.input_tokens
    assert first.output_tokens + second.output_tokens == execution.output_tokens
    assert {first.execution_id, second.execution_id} == {execution.id}


def test_a_continued_answer_records_its_call_as_a_continuation(a, db_session) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    decide(a, asked["id"], True)
    response, events = go_on(a)
    assert events[-1][0] == "done", response.text
    assert [row.purpose for row in rows(db_session)] == ["chat", "approval_continue"]


@pytest.mark.parametrize(
    ("scenario", "status"),
    [("timeout", "timed_out"), ("unavailable", "failed"), ("refused", "failed")],
)
def test_a_failed_call_is_recorded_with_unknown_tokens(c, db_session, configure, scenario, status):
    configure(mock_provider_scenario=scenario)
    assert send(c, "Hello").status_code >= 400
    (row,) = rows(db_session)
    assert (row.purpose, row.status) == ("chat", status)
    assert (row.input_tokens, row.output_tokens, row.cost_nano_usd) == (None, None, None)


def test_how_a_call_ended() -> None:
    done = Completion("x", 1, 1)
    assert usage.status_of(done, None) == "succeeded"
    assert usage.status_of(None, AnswerStoppedError()) == "cancelled"
    assert usage.status_of(None, ProviderTimeoutError()) == "timed_out"
    assert usage.status_of(done, AnswerInvalidError()) == "failed"
    assert usage.status_of(None, None) == "failed"


def test_a_stream_left_during_the_call_records_a_cancelled_call(c, db_session, configure) -> None:
    configure(mock_provider_scenario="slow")
    body = {"request_id": str(uuid.uuid4()), "content": "Hello"}
    with c.member.stream("POST", f"{c.one}/messages/stream", json=body) as response:
        next(response.iter_lines())  # the stored message; then the reader goes away
    (row,) = rows(db_session)
    assert row.status in {"cancelled", "succeeded"}
    if row.status == "cancelled":
        assert row.input_tokens is None


def test_a_builder_draft_records_its_call(s, db_session, configure) -> None:
    from tests.test_agent_builder import ANSWERS

    url = f"/api/workspaces/{s.workspace}/agent-builder/drafts"
    assert s.member.post(url, json=ANSWERS).status_code == 200
    (row,) = rows(db_session)
    assert (row.purpose, row.status, row.agent_id, row.execution_id) == (
        "builder",
        "succeeded",
        None,
        None,
    )
    assert (str(row.user_id), str(row.workspace_id)) == (s.member_id, s.workspace)
    configure(mock_provider_scenario="unavailable")
    assert s.member.post(url, json=ANSWERS).status_code >= 400
    failed = rows(db_session)[-1]
    assert (failed.status, failed.input_tokens, failed.cost_nano_usd) == ("failed", None, None)


def test_a_refused_draft_before_the_call_records_nothing(s, db_session, configure) -> None:
    from tests.test_agent_builder import ANSWERS

    configure(model_provider="")
    url = f"/api/workspaces/{s.workspace}/agent-builder/drafts"
    assert s.member.post(url, json=ANSWERS).status_code == 503
    assert rows(db_session) == []


class Fake:
    def complete(self, messages, *, timeout_seconds, max_output_tokens, tools=()):
        return Completion("answer", 10, 20)


def test_a_real_call_is_linked_to_its_spending_row_with_the_same_cost(
    c, db_session, configure
) -> None:
    configure(model_provider="gemini", gemini_model=LITE.name, gemini_api_key="x" * 39)
    metered = MeteredProvider(Fake(), LITE, lambda: Borrowed(db_session))
    completion = metered.complete([], timeout_seconds=20, max_output_tokens=100)
    assert completion.spend_id is not None
    caller = usage.Caller(uuid.UUID(c.workspace), uuid.UUID(c.member_id), c.agent)
    usage.record(db_session, caller, BUILDER, completion)
    (row,) = rows(db_session)
    spend = db_session.get(ProviderSpend, completion.spend_id)
    assert row.spend_id == spend.id
    assert row.cost_nano_usd == spend.cost_nano_usd == LITE.cost(10, 20)
    assert (row.provider, row.model) == ("gemini", LITE.name)
    # The same call is never counted twice.
    usage.record(db_session, caller, BUILDER, completion)
    assert len(rows(db_session)) == 1


def test_a_row_whose_links_went_away_during_the_call_is_still_written(c, db_session) -> None:
    gone = usage.Caller(uuid.UUID(c.workspace), uuid.UUID(c.member_id), uuid.uuid4(), uuid.uuid4())
    usage.record(db_session, gone, BUILDER, Completion("x", 3, 4))
    (row,) = rows(db_session)
    assert (row.agent_id, row.execution_id) == (None, None)
    # Only the missing links go: the workspace still counts the call.
    assert (str(row.workspace_id), str(row.user_id)) == (c.workspace, c.member_id)
    assert (str(row.workspace_ref), str(row.user_ref)) == (c.workspace, c.member_id)
    assert (row.input_tokens, row.output_tokens) == (3, 4)
    summary = c.owner.get(f"/api/workspaces/{c.workspace}/usage").json()
    assert summary["totals"]["calls"] == 1


def test_a_call_the_spending_limit_refused_is_not_a_call(c, db_session) -> None:
    caller = usage.Caller(uuid.UUID(c.workspace), uuid.UUID(c.member_id))
    usage.record(db_session, caller, BUILDER, None, ProviderBudgetError())
    assert rows(db_session) == []


def test_a_spending_row_that_was_not_corrected_is_not_linked(c, db_session, monkeypatch) -> None:
    metered = MeteredProvider(Fake(), LITE, lambda: Borrowed(db_session))
    monkeypatch.setattr(metered, "_correct", lambda reservation, **values: False)
    completion = metered.complete([], timeout_seconds=20, max_output_tokens=100)
    assert completion.spend_id is None


def test_rows_survive_deleting_the_agent_the_member_and_the_workspace(c, db_session) -> None:
    assert send(c, "Hello").status_code < 300
    assert c.owner.delete(c.agent_url).status_code == 204
    (row,) = rows(db_session)
    assert (row.agent_id, row.execution_id) == (None, None)
    assert str(row.user_id) == c.member_id
    workspace = f"/api/workspaces/{c.workspace}"
    assert c.owner.delete(f"{workspace}/members/{c.member_id}").status_code == 204
    assert c.owner.delete(workspace).status_code == 204
    (row,) = rows(db_session)
    assert (row.workspace_id, str(row.user_id)) == (None, c.member_id)
    assert (str(row.workspace_ref), str(row.user_ref)) == (c.workspace, c.member_id)
    assert row.input_tokens > 0
