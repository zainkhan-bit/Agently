"""Tool calls inside an answer: validated before anything runs, recorded without their text, and
always ending in a text answer. The mock asks for the tools typed in the message."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import logging
import uuid

import pytest
from sqlalchemy import select, text

from app.models import Execution, ToolCallRecord
from app.modules.providers.mock import MockProvider
from app.modules.tools.validation import fingerprint
from tests.auth_helpers import use_provider
from tests.test_agents_api import s
from tests.test_conversations import c
from tests.test_runtime import records, send, stored, stream
from tests.tool_helpers import BOOM

pytestmark = pytest.mark.db


class Spy(MockProvider):
    """The mock, recording what each call was offered and given."""

    def __init__(self, scenario: str = "ok") -> None:
        super().__init__(scenario)
        self.calls: list[tuple[list, tuple]] = []

    def stream(self, messages, *, tools=(), **limits):
        self.calls.append((list(messages), tuple(tool.name for tool in tools)))
        return super().stream(messages, tools=tools, **limits)


@pytest.fixture
def t(c, fake_tools, auth_app):
    c.tools = fake_tools
    c.spy = Spy()
    use_provider(auth_app, lambda: c.spy)
    enable(c, ["echo", "other", "slow", "big", "boom"])
    return c


def enable(c, tools: list[str], version: int = 1) -> None:
    response = c.owner.patch(f"{c.url}/{c.agent}", json={"version": version, "tools": tools})
    assert response.status_code == 200, response.text


def calls(session) -> list[tuple]:
    session.rollback()
    rows = session.scalars(
        select(ToolCallRecord)
        .order_by(ToolCallRecord.created_at)
        .execution_options(populate_existing=True)
    )
    return [(r.tool_name, r.status, r.error_code) for r in rows]


def answer(response) -> str:
    assert response.status_code == 201, response.text
    return response.json()["answer"]["content"]


def test_a_tool_runs_once_with_validated_arguments_and_its_result_reaches_the_model(
    t, db_session
) -> None:
    content = answer(send(t, 'Look this up\n[[tool:echo {"text": "x<y"}]]'))
    assert t.tools.names() == ["echo"]
    name, context, values = t.tools.runs[0]
    assert values.text == "x<y"
    assert content.startswith("Using a tool.\nSample answer, made without AI.")
    assert content.endswith('<tool_result name="echo" status="ok">\necho: x&lt;y\n</tool_result>')
    assert [offered for _, offered in t.spy.calls] == [("big", "boom", "echo", "other", "slow")] * 2
    row = db_session.scalars(select(ToolCallRecord)).one()
    execution = db_session.scalars(select(Execution)).one()
    assert (row.tool_name, row.status, row.error_code) == ("echo", "succeeded", None)
    assert (row.execution_id, row.conversation_id) == (execution.id, t.chat_id)
    assert (row.agent_id, row.agent_version) == (t.agent, 2) == (execution.agent_id, 2)
    assert (str(row.user_id), str(row.workspace_id)) == (t.member_id, t.workspace)
    assert row.argument_bytes == len('{"text": "x<y"}') and row.duration_ms >= 0
    assert row.argument_fingerprint == fingerprint("echo", '{"text":"x<y"}')
    assert stored(db_session)[1] == ("assistant", content, 2)
    assert records(db_session) == [("succeeded", None, 1, 2)]


def test_the_tool_runs_for_the_session_never_for_what_the_model_claims(t) -> None:
    other = str(uuid.uuid4())
    typed = (
        f'[[tool:echo {{"text": "a", "workspace_id": "{other}"}}]]\n[[tool:echo {{"text": "b"}}]]'
    )
    content = answer(send(t, typed))
    assert 'code="invalid_arguments"' in content
    assert t.tools.runs == []  # refused, and nothing more was offered
    answer(send(t, '[[tool:echo {"text": "b"}]]'))
    _, context, _ = t.tools.runs[0]
    assert (str(context.workspace_id), str(context.user_id)) == (t.workspace, t.member_id)
    assert (context.agent_id, context.agent_version, context.conversation_id) == (
        t.agent,
        2,
        t.chat_id,
    )


def test_a_model_that_asks_every_round_still_ends_with_a_text_answer(t, db_session) -> None:
    t.spy = Spy("tool_loop")
    content = answer(send(t, '[[tool:echo {"text": "again"}]]'))
    assert t.tools.names() == ["echo"] * 3
    offered = [tools for _, tools in t.spy.calls]
    assert len(offered) == 4 and all(offered[:3]) and offered[3] == ()
    assert calls(db_session) == [("echo", "succeeded", None)] * 3
    assert "Sample answer" in content and content.count("echo: again") == 3
    assert records(db_session) == [("succeeded", None, 1, 2)]


def test_a_tool_the_agent_did_not_enable_never_runs(t, db_session) -> None:
    enable(t, ["echo"], version=2)
    content = answer(send(t, "[[tool:other {}]]"))
    assert t.tools.runs == []
    assert calls(db_session) == [("other", "refused", "tool_not_enabled")]
    assert '<tool_result name="other" status="error" code="tool_not_enabled">' in content
    assert [tools for _, tools in t.spy.calls] == [("echo",), ()]


def test_an_unknown_tool_is_refused_and_its_name_is_not_kept(t, db_session) -> None:
    content = answer(send(t, "[[tool:SECRET-shell {}]]"))
    assert calls(db_session) == [(None, "refused", "tool_not_found")]
    assert '<tool_result status="error" code="tool_not_found">' in content


def test_unknown_fields_are_refused_and_the_handler_is_not_called(t, db_session) -> None:
    answer(send(t, '[[tool:echo {"text": "hi", "admin": true}]]'))
    assert t.tools.runs == []
    assert calls(db_session) == [("echo", "refused", "invalid_arguments")]


def test_a_sensitive_tool_never_runs_even_if_a_version_names_it(t, db_session) -> None:
    db_session.execute(text("UPDATE agent_versions SET tools = '{danger,echo}'"))
    db_session.commit()
    content = answer(send(t, "[[tool:danger {}]]"))
    assert t.tools.runs == []
    assert calls(db_session) == [("danger", "refused", "approval_required")]
    assert 'code="approval_required"' in content
    assert [tools for _, tools in t.spy.calls] == [("echo",), ()]  # never offered


def test_calls_after_a_refusal_in_the_same_reply_are_skipped(t, db_session) -> None:
    answer(send(t, '[[tool:shell {}]] [[tool:echo {"text": "a"}]]'))
    assert t.tools.runs == []
    assert calls(db_session) == [
        (None, "refused", "tool_not_found"),
        ("echo", "refused", "tool_skipped"),
    ]
    tool_messages = [m for m in t.spy.calls[-1][0] if m.role == "tool"]
    assert [m.tool_call_id for m in tool_messages] == ["call_1", "call_2"]


def test_only_three_calls_run_in_one_answer(t, db_session) -> None:
    batch = " ".join(f'[[tool:echo {{"text": "{n}"}}]]' for n in range(5))
    answer(send(t, batch))
    assert t.tools.names() == ["echo"] * 3
    assert [status for _, status, _ in calls(db_session)] == ["succeeded"] * 3 + ["refused"] * 2
    assert {code for *_, code in calls(db_session)[3:]} == {"tool_limit_reached"}


def test_a_failing_tool_gives_only_a_code(t, db_session, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    content = answer(send(t, "[[tool:boom {}]]"))
    assert calls(db_session) == [("boom", "failed", "tool_failed")]
    assert 'code="tool_failed"' in content
    everything = content + caplog.text + str(t.spy.calls)
    assert BOOM not in everything and "RuntimeError" in caplog.text


def test_too_much_output_never_reaches_the_model(t, db_session) -> None:
    content = answer(send(t, "[[tool:big {}]]"))
    assert calls(db_session) == [("big", "failed", "tool_output_too_large")]
    assert "x" * 101 not in str([m.content for m in t.spy.calls[-1][0]])
    assert 'code="tool_output_too_large"' in content


def test_tool_calls_when_none_were_offered_are_broken_output(c, auth_app, db_session) -> None:
    content = '[[tool:echo {"text": "a"}]]'

    class Pushy(MockProvider):
        def stream(self, messages, *, tools=(), **limits):
            fake = (MockProvider().complete(messages, tools=(TOOL,), **limits),)
            yield from fake

    from app.modules.providers.contract import ToolDefinition

    TOOL = ToolDefinition("echo", "x", {})
    use_provider(auth_app, Pushy)
    response = send(c, content)
    assert response.json()["error"]["code"] == "provider_unavailable"
    assert calls(db_session) == []


def test_one_agents_tools_do_not_apply_to_another(t, db_session) -> None:
    second = t.owner.post(t.url, json={"name": "Second", "instructions": "Be kind."}).json()
    chats = f"{t.url}/{second['id']}/conversations"
    chat = t.member.post(chats).json()["id"]
    answer(send(t, '[[tool:echo {"text": "a"}]]', one=f"{chats}/{chat}"))
    assert t.tools.runs == []
    assert t.spy.calls[-1][1] == ()


def test_arguments_and_results_are_never_logged_or_stored(t, db_session, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    answer(send(t, '[[tool:echo {"text": "CANARY-arg"}]]'))
    assert "CANARY" not in caplog.text
    row = db_session.execute(text("SELECT * FROM tool_calls")).one()
    assert "CANARY" not in str(tuple(row))
    assert "echo: CANARY" not in caplog.text


def test_an_answer_lists_the_tools_that_gave_a_result(t, db_session) -> None:
    response = send(t, '[[tool:echo {"text": "a"}]] [[tool:other {}]]\n[[tool:echo {"text": "b"}]]')
    body = response.json()
    assert body["answer"]["tools_used"] == ["echo", "other"]
    assert body["message"]["tools_used"] == []
    history = t.member.get(f"{t.one}/messages").json()["items"]
    assert [m["tools_used"] for m in history] == [[], ["echo", "other"]]
    _, events = stream(t, '[[tool:echo {"text": "c"}]]')
    assert events[-1][1]["answer"]["tools_used"] == ["echo"]


def test_refused_or_failed_calls_are_not_listed(t) -> None:
    body = send(t, "[[tool:boom {}]]").json()
    assert body["answer"]["tools_used"] == []
    body = send(t, "[[tool:shell {}]]").json()
    assert body["answer"]["tools_used"] == []
