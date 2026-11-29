"""Tool call records: what the database refuses, and that they go with what they belong to."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.core import clock
from app.models import (
    Agent,
    Conversation,
    Execution,
    Membership,
    ToolApproval,
    ToolCallRecord,
    User,
)
from tests.test_agents_api import create, s
from tests.test_conversations import c, start
from tests.test_runtime import send

pytestmark = pytest.mark.db


def record(session, execution: Execution, **changes) -> ToolCallRecord:
    values = {
        "execution_id": execution.id,
        "conversation_id": execution.conversation_id,
        "workspace_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
        "agent_id": execution.agent_id,
        "agent_version": execution.agent_version,
        "tool_name": "echo",
        "status": "succeeded",
        "error_code": None,
        "duration_ms": 1,
        "argument_bytes": 2,
        "argument_fingerprint": "a" * 64,
    }
    row = ToolCallRecord(**(values | changes))
    session.add(row)
    session.flush()
    return row


@pytest.fixture
def answered(c, db_session):
    assert send(c).status_code == 201
    c.execution = db_session.scalars(select(Execution)).one()
    record(db_session, c.execution)
    db_session.commit()
    return c


def tool_records(session) -> int:
    session.rollback()
    return session.scalar(select(func.count()).select_from(ToolCallRecord))


def test_existing_versions_have_no_tools(answered, db_session) -> None:
    tools = db_session.execute(text("SELECT tools FROM agent_versions")).scalars().all()
    assert tools == [[]]


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "succeeded", "error_code": "tool_failed"},
        {"status": "refused", "error_code": None},
        {"status": "unknown", "error_code": "x"},
        {"duration_ms": -1},
        {"argument_bytes": -1},
        {"argument_fingerprint": "not-hex"},
    ],
)
def test_the_database_refuses_inconsistent_records(answered, db_session, changes) -> None:
    with pytest.raises(IntegrityError):
        record(db_session, answered.execution, **changes)


def test_a_version_holds_at_most_ten_tools(answered, db_session) -> None:
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE agent_versions SET tools = :tools"),
            {"tools": [f"t{i}" for i in range(11)]},
        )


@pytest.mark.parametrize(
    "remove",
    [
        lambda c: delete(Conversation).where(Conversation.id == c.chat_id),
        lambda c: delete(Agent).where(Agent.id == c.agent),
        lambda c: delete(Membership).where(Membership.user_id == uuid.UUID(c.member_id)),
        lambda c: delete(User).where(User.id == uuid.UUID(c.member_id)),
    ],
    ids=["conversation", "agent", "membership", "user"],
)
def test_records_go_with_what_they_belong_to(answered, db_session, remove) -> None:
    assert tool_records(db_session) == 1
    db_session.execute(remove(answered))
    db_session.commit()
    assert tool_records(db_session) == 0


def approval(session, execution: Execution, **changes) -> ToolApproval:
    values = {
        "execution_id": execution.id,
        "conversation_id": execution.conversation_id,
        "workspace_id": uuid.uuid4(),
        "user_id": uuid.uuid4(),
        "agent_id": execution.agent_id,
        "agent_version": execution.agent_version,
        "call_id": "call_1",
        "tool_name": "save_memory_note",
        "status": "pending",
        "arguments": {"text": "x"},
        "summary": "x",
        "argument_fingerprint": "b" * 64,
        "expires_at": clock.now() + timedelta(minutes=10),
    }
    row = ToolApproval(**(values | changes))
    session.add(row)
    session.flush()
    return row


@pytest.mark.parametrize(
    "changes",
    [
        {"arguments": None},
        {"summary": None},
        {"status": "approved", "arguments": None, "summary": None},
        {"status": "denied", "decided_at": clock.now()},
        {"status": "expired", "arguments": None, "summary": None, "decided_at": clock.now()},
        {"status": "maybe"},
    ],
)
def test_the_database_refuses_inconsistent_approvals(answered, db_session, changes) -> None:
    with pytest.raises(IntegrityError):
        approval(db_session, answered.execution, **changes)


def test_a_decided_approval_keeps_only_its_record(answered, db_session) -> None:
    row = approval(
        db_session,
        answered.execution,
        status="approved",
        arguments=None,
        summary=None,
        decided_at=clock.now(),
    )
    assert row.id is not None


def test_a_waiting_answer_must_keep_what_it_needs_and_stay_unfinished(answered, db_session) -> None:
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE executions SET status = 'waiting_approval', answer_sequence = NULL")
        )
    db_session.rollback()


@pytest.mark.parametrize(
    "remove",
    [
        lambda c: delete(Conversation).where(Conversation.id == c.chat_id),
        lambda c: delete(Membership).where(Membership.user_id == uuid.UUID(c.member_id)),
    ],
    ids=["conversation", "membership"],
)
def test_approvals_go_with_what_they_belong_to(answered, db_session, remove) -> None:
    approval(db_session, answered.execution)
    db_session.commit()
    db_session.execute(remove(answered))
    db_session.commit()
    db_session.rollback()
    assert db_session.scalar(select(func.count()).select_from(ToolApproval)) == 0
