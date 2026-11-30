"""Sensitive tools: an answer pauses until the conversation's owner approves or denies each call,
once and in time, and only the approved arguments ever run. The mock asks for typed tools."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import dataclasses
import threading
import uuid
from datetime import timedelta
from types import MappingProxyType

import pytest
from sqlalchemy import select, text, update

from app.core import clock
from app.models import Execution, MemoryNote, ToolApproval
from app.modules.providers.contract import ProviderError
from app.modules.tools import memory_tool, registry
from app.modules.tools.memory_tool import SAVE_MEMORY_NOTE
from tests.test_agents_api import s
from tests.test_conversations import c
from tests.test_runtime import records, send, stored, stream
from tests.test_runtime_tools import Spy, answer, calls, enable, t

pytestmark = pytest.mark.db

ASK = '[[tool:danger {"text": "hello"}]]'


@pytest.fixture
def a(t):
    enable(t, ["danger", "echo"], version=2)
    t.base = f"{t.one}/approvals"
    return t


def asks(c) -> list[dict]:
    response = c.member.get(c.base)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def decide(c, approval_id: str, approve: bool, client=None):
    return (client or c.member).post(f"{c.base}/{approval_id}/decision", json={"approve": approve})


def go_on(c):
    response = c.member.post(f"{c.base}/continue")
    from tests.test_runtime import _parse

    return response, _parse(response.text) if response.status_code == 200 else []


def execution(session) -> Execution:
    session.rollback()
    return session.scalars(select(Execution).execution_options(populate_existing=True)).one()


def test_a_sensitive_call_pauses_the_answer_and_runs_nothing(a, db_session) -> None:
    _, events = stream(a, f"Change it\n{ASK}")
    assert [name for name, _ in events] == ["message", "piece", "approval"]
    asked = events[-1][1]["approvals"]
    assert [(x["tool_name"], x["status"], x["summary"]) for x in asked] == [
        ("danger", "pending", "Change something: hello")
    ]
    assert a.tools.runs == []
    assert len(a.spy.calls) == 1
    paused = execution(db_session)
    assert (paused.status, paused.answer_sequence, paused.finished_at) == (
        "waiting_approval",
        None,
        None,
    )
    assert stored(db_session) == [("user", f"Change it\n{ASK}", None)]
    row = db_session.scalars(select(ToolApproval)).one()
    expires = row.expires_at - row.created_at
    assert timedelta(minutes=9, seconds=59) <= expires <= timedelta(minutes=10, seconds=1)
    assert asks(a)[0]["message_sequence"] == 1 and asks(a)[0]["answer_sequence"] is None


def test_the_plain_send_says_the_answer_waits(a) -> None:
    body = send(a, ASK).json()
    assert body["answer"] is None
    assert [x["tool_name"] for x in body["approvals"]] == ["danger"]


def test_a_waiting_answer_holds_the_conversation(a) -> None:
    send(a, ASK)
    response = send(a, "Something else")
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "answer_waiting_approval",
    )


def test_an_approved_call_runs_exactly_once_and_the_answer_goes_on(a, db_session) -> None:
    send(a, f"Change it\n{ASK}")
    (asked,) = asks(a)
    decided = decide(a, asked["id"], True)
    assert decided.status_code == 200 and decided.json()["status"] == "approved"
    assert decided.json()["summary"] is None
    response, events = go_on(a)
    assert response.status_code == 200, response.text
    done = events[-1]
    assert done[0] == "done"
    content = done[1]["answer"]["content"]
    assert content.startswith("Using a tool.\nSample answer")
    assert "changed: hello" in content
    assert done[1]["answer"]["tools_used"] == ["danger"]
    assert a.tools.names() == ["danger"]
    _, context, values = a.tools.runs[0]
    assert values.text == "hello"
    assert (str(context.user_id), context.conversation_id) == (a.member_id, a.chat_id)
    assert a.spy.calls[-1][1] == ()  # the continuation offers no tools
    assert records(db_session) == [("succeeded", None, 1, 2)]
    assert calls(db_session)[-1] == ("danger", "succeeded", None)
    row = db_session.scalars(select(ToolApproval)).one()
    assert (row.status, row.arguments, row.summary) == ("approved", None, None)
    assert execution(db_session).paused is None
    assert go_on(a)[0].json()["error"]["code"] == "nothing_waiting"


def test_a_denied_call_never_runs_and_the_model_is_told(a, db_session) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    assert decide(a, asked["id"], False).json()["status"] == "denied"
    response, events = go_on(a)
    assert events[-1][0] == "done"
    assert a.tools.runs == []
    assert 'code="approval_denied"' in events[-1][1]["answer"]["content"]
    assert calls(db_session)[-1] == ("danger", "refused", "approval_denied")
    assert asks(a)[0]["status"] == "denied"


def test_an_expired_request_cannot_be_approved_and_the_model_is_told(a, db_session) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    db_session.execute(update(ToolApproval).values(expires_at=clock.now() - timedelta(seconds=1)))
    db_session.commit()
    assert asks(a)[0]["status"] == "expired" and asks(a)[0]["summary"] is None
    response = decide(a, asked["id"], True)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "approval_expired")
    response, events = go_on(a)
    assert a.tools.runs == []
    assert 'code="approval_expired"' in events[-1][1]["answer"]["content"]
    assert calls(db_session)[-1] == ("danger", "refused", "approval_expired")


def test_a_request_is_decided_once(a) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    decide(a, asked["id"], False)
    response = decide(a, asked["id"], True)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "approval_decided")


def test_the_answer_goes_on_only_once_nothing_is_pending(a) -> None:
    send(a, ASK)
    response, _ = go_on(a)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "approvals_pending")


def test_only_the_conversation_owner_can_decide(a) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    assert decide(a, asked["id"], True, client=a.owner).status_code == 404
    assert asks(a)[0]["status"] == "pending"


def test_changed_arguments_never_run(a, db_session) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    decide(a, asked["id"], True)
    row = execution(db_session)
    paused = dict(row.paused)
    paused["calls"] = [{**paused["calls"][0], "arguments": '{"text": "something else"}'}]
    db_session.execute(update(Execution).values(paused=paused))
    db_session.commit()
    response, events = go_on(a)
    assert a.tools.runs == []
    assert calls(db_session)[-1] == ("danger", "failed", "tool_failed")


def test_other_calls_in_a_reply_that_waits_are_skipped(a, db_session) -> None:
    send(a, f'[[tool:echo {{"text": "a"}}]] {ASK}')
    assert a.tools.runs == []
    assert calls(db_session) == [("echo", "refused", "tool_skipped")]
    (asked,) = asks(a)
    decide(a, asked["id"], True)
    response, events = go_on(a)
    content = events[-1][1]["answer"]["content"]
    assert 'name="echo" status="error" code="tool_skipped"' in content
    assert "changed: hello" in content


def test_two_sensitive_calls_are_decided_one_by_one(a, db_session) -> None:
    send(a, '[[tool:danger {"text": "yes"}]] [[tool:danger {"text": "no"}]]')
    first, second = asks(a)
    decide(a, first["id"], True)
    assert go_on(a)[0].json()["error"]["code"] == "approvals_pending"
    decide(a, second["id"], False)
    response, events = go_on(a)
    content = events[-1][1]["answer"]["content"]
    assert [values.text for _, _, values in a.tools.runs] == ["yes"]
    assert "changed: yes" in content and 'code="approval_denied"' in content


def test_a_proposal_that_cannot_work_is_answered_at_once(a, db_session) -> None:
    content = answer(send(a, '[[tool:danger {"text": "refuse"}]]'))
    assert asks(a) == []
    assert "Error: refused" in content
    assert calls(db_session) == [("danger", "refused", "proposal_refused")]


def test_a_decision_made_meanwhile_is_never_overwritten(a, db_session) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    loaded = db_session.get(ToolApproval, uuid.UUID(asked["id"]))
    assert loaded.status == "pending"  # an older copy, as a request may hold
    db_session.execute(
        text(
            "UPDATE tool_approvals SET status = 'denied', decided_at = now(), "
            "arguments = NULL, summary = NULL"
        )
    )
    db_session.commit()
    response = decide(a, asked["id"], True)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "approval_decided")
    db_session.expire_all()
    assert db_session.get(ToolApproval, uuid.UUID(asked["id"])).status == "denied"


def test_a_failed_continuation_waits_again_and_never_runs_a_call_twice(
    a, db_session, monkeypatch
) -> None:
    from app.modules.runtime import service

    slots = threading.BoundedSemaphore(8)
    monkeypatch.setattr(service, "_slots", slots)
    send(a, ASK)
    (asked,) = asks(a)
    decide(a, asked["id"], True)
    real = a.spy.stream

    def refused(messages, **limits):
        yield from ()
        raise ProviderError()

    a.spy.stream = refused
    response, events = go_on(a)
    assert events[-1][0] == "error"
    assert [slots.acquire(blocking=False) for _ in range(8)] == [True] * 8
    for _ in range(8):
        slots.release()
    assert a.tools.names() == ["danger"]
    assert execution(db_session).status == "waiting_approval"
    assert asks(a)[0]["waiting"] is True
    a.spy.stream = real
    response, events = go_on(a)
    assert events[-1][0] == "done"
    assert a.tools.names() == ["danger"]  # not run again
    assert "changed: hello" in events[-1][1]["answer"]["content"]
    assert execution(db_session).paused is None


def test_a_waiting_answer_can_be_discarded(a, db_session) -> None:
    send(a, ASK)
    discarded = a.member.post(f"{a.base}/discard")
    assert discarded.status_code == 204
    row = execution(db_session)
    assert (row.status, row.error_code, row.paused) == ("failed", "discarded", None)
    listed = asks(a)
    assert listed[0]["status"] == "expired" and listed[0]["waiting"] is False
    assert a.tools.runs == []
    assert send(a, "Something else").status_code == 201
    assert a.member.post(f"{a.base}/discard").json()["error"]["code"] == "nothing_waiting"


def test_the_list_says_what_waits_and_what_was_shown(a) -> None:
    send(a, f"Change it\n{ASK}")
    body = a.member.get(a.base).json()
    assert body["items"][0]["waiting"] is True
    assert body["waiting_text"] == "Using a tool.\n"


def test_a_check_that_fails_is_a_refusal_not_a_crash(a, db_session, monkeypatch) -> None:
    tools = dict(registry.get_registry())

    def broken(context, values):
        raise RuntimeError("database gone")

    tools["danger"] = dataclasses.replace(tools["danger"], precheck=broken)
    monkeypatch.setattr(registry, "_TOOLS", MappingProxyType(tools))
    content = answer(send(a, ASK))
    assert "could not be checked" in content
    assert asks(a) == []


# save_memory_note, the one production sensitive tool


class Borrowed:
    """The test's session for the tool's own, which stays open afterwards."""

    def __init__(self, session) -> None:
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *exc) -> None:
        return None


@pytest.fixture
def m(a, db_session, monkeypatch):
    tools = dict(registry.get_registry())
    tools["save_memory_note"] = SAVE_MEMORY_NOTE
    monkeypatch.setattr(registry, "_TOOLS", MappingProxyType(tools))
    monkeypatch.setattr(memory_tool, "_new_session", lambda: Borrowed(db_session))
    enable(a, ["save_memory_note"], version=3)
    return a


def notes(session) -> list[str]:
    session.rollback()
    return list(session.scalars(select(MemoryNote.text)))


def test_an_approved_memory_note_is_saved(m, db_session) -> None:
    send(m, '[[tool:save_memory_note {"text": "likes rye bread"}]]')
    (asked,) = asks(m)
    assert asked["summary"] == "Save this note to your memory: likes rye bread"
    assert notes(db_session) == []
    decide(m, asked["id"], True)
    response, events = go_on(m)
    assert events[-1][0] == "done"
    assert notes(db_session) == ["likes rye bread"]
    assert "Saved the note" in events[-1][1]["answer"]["content"]


def test_a_denied_memory_note_is_not_saved(m, db_session) -> None:
    send(m, '[[tool:save_memory_note {"text": "likes rye bread"}]]')
    (asked,) = asks(m)
    decide(m, asked["id"], False)
    go_on(m)
    assert notes(db_session) == []


def test_a_secret_is_never_proposed(m, db_session) -> None:
    secret = "my password is " + "hunter2-horse"
    content = answer(send(m, f'[[tool:save_memory_note {{"text": "{secret}"}}]]'))
    assert asks(m) == []
    assert "looks like a secret" in content
    assert notes(db_session) == []


def test_with_memory_off_nothing_is_proposed(m, db_session) -> None:
    switched = m.member.put(f"{m.url}/{m.agent}/memory/settings", json={"enabled": False})
    assert switched.status_code in (200, 204), switched.text
    content = answer(send(m, '[[tool:save_memory_note {"text": "likes rye"}]]'))
    assert asks(m) == []
    assert "memory is off" in content


def test_the_memory_rule_changes_only_when_the_tool_is_offered(m) -> None:
    send(m, '[[tool:save_memory_note {"text": "likes rye"}]]')
    system = m.spy.calls[0][0][0].content
    assert "save_memory_note tool" in system
    assert "You cannot save anything for later conversations" not in system


def test_the_continued_answer_is_given_the_earlier_rounds_of_the_turn(a, db_session) -> None:
    send(a, f'Look it up, then change it\n[[tool:echo {{"text": "first"}}]]\n{ASK}')
    assert a.tools.names() == ["echo"]
    (asked,) = asks(a)
    decide(a, asked["id"], True)
    response, events = go_on(a)
    assert events[-1][0] == "done", response.text
    assert a.tools.names() == ["echo", "danger"]  # the earlier call never runs again
    given, offered = a.spy.calls[-1]
    assert offered == ()
    later = [(m.role.value, [c.name for c in m.tool_calls], m.tool_call_id) for m in given[2:]]
    echo_id = given[2].tool_calls[0].id
    danger_id = given[4].tool_calls[0].id
    assert later == [
        ("assistant", ["echo"], None),
        ("tool", [], echo_id),
        ("assistant", ["danger"], None),
        ("tool", [], danger_id),
    ]
    assert "echo: first" in given[3].content
    assert "changed: hello" in given[5].content
    # Only the last reply's own text goes with its call.
    assert given[4].content == "Using a tool.\n"


def test_the_continued_answer_keeps_the_language_rule(a) -> None:
    send(a, ASK)
    (asked,) = asks(a)
    decide(a, asked["id"], False)
    go_on(a)
    system = a.spy.calls[-1][0][0].content
    assert "Answer in the language of the person's latest message" in system
