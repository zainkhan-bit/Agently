"""Tool calls within the answer's limits: one deadline, the worker slot, the spending limit, stop,
the hourly cap per conversation, and a person who leaves while a tool runs."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import dataclasses
import threading
import time
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select

from app.core import clock
from app.models import Execution, Membership, ProviderSpend, ToolCallRecord
from app.modules.providers.contract import ProviderBudgetError
from app.modules.providers.models import GEMINI_MODELS
from app.modules.providers.spending import MeteredProvider
from app.modules.runtime import service
from app.modules.tools import registry
from tests.auth_helpers import use_provider
from tests.test_agents_api import create, s
from tests.test_conversations import c, start
from tests.test_runtime import in_thread, live_records, records, send, stop, stream
from tests.test_runtime_tools import Spy, answer, calls, enable, t
from tests.test_spending import sessions
from tests.test_workspace_concurrency import factory, two_owners

pytestmark = pytest.mark.db


def test_a_slow_tool_is_stopped_and_the_answer_still_comes_within_the_deadline(
    t, db_session, configure
) -> None:
    configure(provider_timeout_seconds=3, runtime_tool_answer_reserve_seconds=1)
    began = time.monotonic()
    content = answer(send(t, "[[tool:slow {}]]"))
    assert time.monotonic() - began < 3.5
    assert t.tools.cancelled.wait(2)  # the tool was told to end
    assert calls(db_session) == [("slow", "timed_out", "tool_timeout")]
    assert 'code="tool_timeout"' in content and "Sample answer" in content
    assert [tools for _, tools in t.spy.calls][1] == ()


def test_no_tools_are_offered_without_time_left_for_the_final_answer(
    t, db_session, configure
) -> None:
    configure(provider_timeout_seconds=3, runtime_tool_answer_reserve_seconds=3)
    content = answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert t.tools.runs == [] and calls(db_session) == []
    assert [tools for _, tools in t.spy.calls] == [()]
    assert "Sample answer" in content


def test_a_round_that_offers_tools_leaves_the_reserve_for_the_answer(t, configure) -> None:
    configure(provider_timeout_seconds=5, runtime_tool_answer_reserve_seconds=2)
    timeouts = []
    real = t.spy.stream

    def timed(messages, *, timeout_seconds, **limits):
        timeouts.append(timeout_seconds)
        return real(messages, timeout_seconds=timeout_seconds, **limits)

    t.spy.stream = timed
    answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert len(timeouts) == 2
    assert timeouts[0] <= 3  # deadline 5 minus the reserve 2
    assert 2 <= timeouts[1] <= 5  # the final answer keeps at least the reserve


def test_a_stop_during_a_quick_last_tool_starts_no_further_model_call(
    t, db_session, monkeypatch
) -> None:
    from sqlalchemy import update

    real = registry.get_registry()["echo"]

    def stop_meanwhile(context, values):
        db_session.execute(update(Execution).values(stop_requested_at=clock.now()))
        db_session.commit()
        return real.handler(context, values)

    quick = dataclasses.replace(real, handler=stop_meanwhile)
    monkeypatch.setattr(registry, "_TOOLS", {**registry.get_registry(), "echo": quick})
    response = send(t, '[[tool:echo {"text": "a"}]]')
    assert response.json()["error"]["code"] == "answer_stopped"
    assert len(t.spy.calls) == 1
    assert calls(db_session) == [("echo", "succeeded", None)]


def test_a_tool_does_not_run_when_the_run_cannot_be_checked(t, db_session, monkeypatch) -> None:
    monkeypatch.setattr(service.Run, "_still_allowed", _unreadable)
    content = answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert t.tools.runs == []
    assert calls(db_session) == [("echo", "failed", "tool_failed")]
    assert 'code="tool_failed"' in content


def _unreadable(self) -> bool:
    return False


def test_a_tool_answer_holds_one_slot_through_every_round(t, monkeypatch) -> None:
    slots = threading.BoundedSemaphore(8)
    monkeypatch.setattr(service, "_slots", slots)
    free = []

    def count_free() -> int:
        taken = [slots.acquire(blocking=False) for _ in range(8)]
        for got in taken:
            if got:
                slots.release()
        return sum(taken)

    echo = registry.get_registry()["echo"]
    watching = dataclasses.replace(
        echo, handler=lambda context, values: (free.append(count_free()), "ok")[1]
    )
    monkeypatch.setattr(registry, "_TOOLS", {**registry.get_registry(), "echo": watching})
    t.spy = Spy("tool_loop")
    answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert free == [7, 7, 7]
    assert count_free() == 8


def test_every_round_reserves_spending_before_it_runs(t, auth_app, sessions) -> None:
    lite = GEMINI_MODELS["gemini-3.5-flash-lite"]
    spy = Spy("tool_loop")
    use_provider(auth_app, lambda: MeteredProvider(spy, lite, sessions))
    answer(send(t, '[[tool:echo {"text": "a"}]]'))
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProviderSpend)) == 4
    assert len(spy.calls) == 4


def test_a_refused_follow_up_call_fails_the_answer_and_keeps_the_tool_record(t, db_session) -> None:
    real = t.spy.stream

    def second_refused(messages, **limits):
        if t.spy.calls:  # refused at the first next(), as the spending limit does it
            yield from ()
            raise ProviderBudgetError()
        yield from real(messages, **limits)

    t.spy.stream = second_refused
    response = send(t, '[[tool:echo {"text": "a"}]]')
    assert response.json()["error"]["code"] == "provider_budget"
    assert calls(db_session) == [("echo", "succeeded", None)]
    assert [row[:2] for row in records(db_session)] == [("failed", "provider_budget")]


@pytest.fixture
def live_tools(factory, two_owners, auth_app, fake_tools, monkeypatch):
    """Requests at the same time, each on its own connection, with the slow tool enabled."""
    monkeypatch.setattr(service, "STOP_CHECK_SECONDS", 0.05)
    clients, ids, workspace_id = two_owners
    url = f"/api/workspaces/{workspace_id}/agents"
    agent = create(clients[0], url, tools=["slow"])
    chats = f"{url}/{agent['id']}/conversations"
    spy = Spy()
    use_provider(auth_app, lambda: spy)
    one = f"{chats}/{start(clients[0], chats)['id']}"
    return SimpleNamespace(
        member=clients[0], one=one, spy=spy, tools=fake_tools, user=ids[0], workspace=workspace_id
    )


def live_calls(factory) -> list[tuple]:
    with factory() as session:
        rows = session.scalars(select(ToolCallRecord).order_by(ToolCallRecord.created_at))
        return [(r.tool_name, r.status, r.error_code) for r in rows]


def test_stopping_cancels_a_running_tool_and_ends_the_answer(live_tools, factory) -> None:
    request = uuid.uuid4()
    thread, results = in_thread(lambda: stream(live_tools, "[[tool:slow {}]]", request_id=request))
    assert live_tools.tools.started.wait(5)
    assert stop(live_tools, request).status_code == 204
    thread.join(5)
    assert live_tools.tools.cancelled.wait(2)
    assert results[0][1][-1][1]["code"] == "answer_stopped"
    assert live_calls(factory) == [("slow", "cancelled", "stopped")]
    assert live_records(factory) == [("cancelled", "stopped", 1, None)]
    assert len(live_tools.spy.calls) == 1  # no model call after the stop


def test_a_person_who_leaves_while_a_tool_runs_gets_nothing_more(live_tools, factory) -> None:
    thread, results = in_thread(lambda: stream(live_tools, "[[tool:slow {}]]"))
    assert live_tools.tools.started.wait(5)
    with factory() as session:
        session.execute(
            delete(Membership).where(
                Membership.user_id == live_tools.user,
                Membership.workspace_id == live_tools.workspace,
            )
        )
        session.commit()
    thread.join(5)
    assert live_tools.tools.cancelled.wait(2)
    assert results[0][1][-1][1]["code"] == "answer_discarded"
    assert len(live_tools.spy.calls) == 1
    assert live_calls(factory) == [] and live_records(factory) == []


def used(db_session, t, number: int, ago: timedelta = timedelta(minutes=5)) -> None:
    answer(send(t, "Hi"))
    execution = db_session.scalars(select(Execution)).first()
    for _ in range(number):
        db_session.add(
            ToolCallRecord(
                execution_id=execution.id,
                conversation_id=t.chat_id,
                workspace_id=uuid.UUID(t.workspace),
                user_id=uuid.UUID(t.member_id),
                agent_id=t.agent,
                agent_version=2,
                tool_name="echo",
                status="succeeded",
                duration_ms=1,
                argument_bytes=1,
                argument_fingerprint="a" * 64,
                created_at=clock.now() - ago,
            )
        )
    db_session.commit()
    t.spy.calls.clear()


def test_a_conversation_that_used_its_hourly_tool_calls_is_offered_none(t, db_session) -> None:
    used(db_session, t, 20)
    answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert t.tools.runs == []
    assert [tools for _, tools in t.spy.calls] == [()]


def test_the_last_call_of_the_hour_runs_and_the_next_is_refused(t, db_session) -> None:
    used(db_session, t, 19)
    answer(send(t, '[[tool:echo {"text": "a"}]] [[tool:echo {"text": "b"}]]'))
    assert t.tools.names() == ["echo"]
    assert calls(db_session)[-2:] == [
        ("echo", "succeeded", None),
        ("echo", "refused", "tool_limit_reached"),
    ]


def test_calls_older_than_an_hour_do_not_count(t, db_session) -> None:
    used(db_session, t, 20, ago=timedelta(minutes=61))
    answer(send(t, '[[tool:echo {"text": "a"}]]'))
    assert t.tools.names() == ["echo"]
