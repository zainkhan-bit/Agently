"""Memory rows: what the database itself guarantees (scope, cascades, the source link)."""

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Agent,
    Conversation,
    Membership,
    MemoryNote,
    MemorySetting,
    StoredMessage,
    User,
)
from tests.test_schema_constraints import make_agent, make_user, make_workspace

pytestmark = pytest.mark.db


def member(db: Session, user: User, workspace) -> None:
    db.add(Membership(user_id=user.id, workspace_id=workspace.id, role="member"))
    db.flush()


def chat_with_message(db: Session, agent: Agent, user: User) -> Conversation:
    chat = Conversation(
        workspace_id=agent.workspace_id, agent_id=agent.id, user_id=user.id, message_count=1
    )
    db.add(chat)
    db.flush()
    db.add(
        StoredMessage(
            conversation_id=chat.id, agent_id=agent.id, sequence=1, role="user", content="q"
        )
    )
    db.flush()
    return chat


def note(db: Session, agent: Agent, user: User, chat: Conversation | None = None) -> MemoryNote:
    row = MemoryNote(
        workspace_id=agent.workspace_id,
        agent_id=agent.id,
        user_id=user.id,
        text="prefers bullet points",
        source_conversation_id=chat.id if chat else None,
        source_sequence=1 if chat else None,
    )
    db.add(row)
    db.flush()
    return row


def setting(db: Session, agent: Agent, user: User) -> None:
    db.add(
        MemorySetting(
            workspace_id=agent.workspace_id, agent_id=agent.id, user_id=user.id, enabled=False
        )
    )
    db.flush()


def count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where))


def setup(db: Session):
    """Two people in one workspace with one agent, and one of them also in a second workspace."""
    alice, bob = make_user(db, "alice@example.com"), make_user(db, "bob@example.com")
    home, other = make_workspace(db, "Home"), make_workspace(db, "Other")
    for person, place in ((alice, home), (bob, home), (alice, other)):
        member(db, person, place)
    agent, elsewhere = make_agent(db, home, alice), make_agent(db, other, alice)
    for person, target in ((alice, agent), (bob, agent), (alice, elsewhere)):
        note(db, target, person)
        setting(db, target, person)
    return alice, bob, home, agent, elsewhere


def test_leaving_a_workspace_deletes_only_that_persons_memory_there(db_session) -> None:
    alice, bob, home, agent, elsewhere = setup(db_session)

    db_session.execute(
        delete(Membership).where(Membership.user_id == alice.id, Membership.workspace_id == home.id)
    )

    assert count(db_session, MemoryNote, MemoryNote.agent_id == agent.id) == 1  # Bob's
    assert count(db_session, MemoryNote, MemoryNote.user_id == bob.id) == 1
    assert count(db_session, MemoryNote, MemoryNote.agent_id == elsewhere.id) == 1
    assert count(db_session, MemorySetting, MemorySetting.user_id == alice.id) == 1  # elsewhere


def test_deleting_the_agent_deletes_its_memory(db_session) -> None:
    _, _, _, agent, elsewhere = setup(db_session)

    db_session.execute(delete(Agent).where(Agent.id == agent.id))

    assert count(db_session, MemoryNote) == count(db_session, MemorySetting) == 1
    assert count(db_session, MemoryNote, MemoryNote.agent_id == elsewhere.id) == 1


def test_deleting_the_account_deletes_its_memory_everywhere(db_session) -> None:
    alice, bob, *_ = setup(db_session)

    db_session.execute(delete(User).where(User.id == alice.id))

    assert count(db_session, MemoryNote, MemoryNote.user_id == alice.id) == 0
    assert count(db_session, MemorySetting, MemorySetting.user_id == alice.id) == 0
    assert count(db_session, MemoryNote, MemoryNote.user_id == bob.id) == 1


def test_deleting_the_conversation_keeps_the_note_without_its_source(db_session) -> None:
    alice, _, _, agent, _ = setup(db_session)
    chat = chat_with_message(db_session, agent, alice)
    saved = note(db_session, agent, alice, chat)

    db_session.execute(delete(Conversation).where(Conversation.id == chat.id))
    db_session.expire_all()

    kept = db_session.get(MemoryNote, saved.id)
    assert kept is not None
    assert (kept.source_conversation_id, kept.source_sequence) == (None, None)


def test_a_half_source_is_refused(db_session) -> None:
    alice, _, _, agent, _ = setup(db_session)
    chat = chat_with_message(db_session, agent, alice)
    db_session.add(
        MemoryNote(
            workspace_id=agent.workspace_id,
            agent_id=agent.id,
            user_id=alice.id,
            text="x",
            source_conversation_id=chat.id,
        )
    )
    with pytest.raises(IntegrityError, match="source_complete"):
        db_session.flush()


def test_an_empty_note_is_refused(db_session) -> None:
    alice, _, _, agent, _ = setup(db_session)
    db_session.add(
        MemoryNote(workspace_id=agent.workspace_id, agent_id=agent.id, user_id=alice.id, text="")
    )
    with pytest.raises(IntegrityError, match="text_not_empty"):
        db_session.flush()


def test_a_note_of_a_non_member_is_refused(db_session) -> None:
    _, _, _, agent, _ = setup(db_session)
    stranger = make_user(db_session, "eve@example.com")
    db_session.add(
        MemoryNote(
            workspace_id=agent.workspace_id, agent_id=agent.id, user_id=stranger.id, text="x"
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
