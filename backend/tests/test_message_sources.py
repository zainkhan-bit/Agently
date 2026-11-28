"""The rows that record which documents an answer cited: what the database itself guarantees."""

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Conversation, Membership, MessageSource, StoredMessage
from tests.test_retrieval import agent, source
from tests.test_schema_constraints import make_user, make_version, make_workspace

pytestmark = pytest.mark.db


def answered(db: Session):
    """A conversation whose second message is an answer, and a ready source of the same agent."""
    user, home = make_user(db), make_workspace(db)
    db.add(Membership(user_id=user.id, workspace_id=home.id, role="owner"))
    owner = agent(db, home)
    db.add(make_version(owner, user))
    chat = Conversation(workspace_id=home.id, agent_id=owner.id, user_id=user.id, message_count=2)
    db.add(chat)
    db.flush()
    db.add_all(
        [
            StoredMessage(
                conversation_id=chat.id, agent_id=owner.id, sequence=1, role="user", content="q"
            ),
            StoredMessage(
                conversation_id=chat.id,
                agent_id=owner.id,
                sequence=2,
                role="assistant",
                content="a",
                agent_version=1,
            ),
        ]
    )
    db.flush()
    return chat, owner, source(db, owner, "Delivery takes 3 to 5 days.")


def cite(db: Session, chat, source_id, agent_id=None, position=0) -> MessageSource:
    row = MessageSource(
        conversation_id=chat.id,
        agent_id=agent_id or chat.agent_id,
        message_sequence=2,
        position=position,
        source_id=source_id,
        page=None,
        chunk_sequence=0,
    )
    db.add(row)
    db.flush()
    return row


def test_deleting_a_cited_source_keeps_the_citation_without_its_source(db_session) -> None:
    chat, _, cited = answered(db_session)
    row = cite(db_session, chat, cited.id)

    db_session.execute(delete(type(cited)).where(type(cited).id == cited.id))
    db_session.expire_all()

    kept = db_session.scalars(select(MessageSource).where(MessageSource.id == row.id)).one()
    assert kept.source_id is None
    assert kept.agent_id == chat.agent_id  # only the source is emptied, not the agent


def test_deleting_the_conversation_deletes_its_citations(db_session) -> None:
    chat, _, cited = answered(db_session)
    cite(db_session, chat, cited.id)

    db_session.execute(delete(Conversation).where(Conversation.id == chat.id))

    assert db_session.scalars(select(MessageSource)).all() == []


def test_a_citation_of_another_agents_source_is_refused(db_session) -> None:
    chat, owner, _ = answered(db_session)
    other = source(db_session, agent(db_session, make_workspace(db_session, "Other")), "x")

    with pytest.raises(IntegrityError, match="fk_message_sources_source_id"):
        cite(db_session, chat, other.id)


def test_a_citation_must_belong_to_a_stored_message(db_session) -> None:
    chat, _, cited = answered(db_session)
    row = MessageSource(
        conversation_id=chat.id,
        agent_id=chat.agent_id,
        message_sequence=9,
        position=0,
        source_id=cited.id,
        chunk_sequence=0,
    )
    db_session.add(row)
    with pytest.raises(IntegrityError, match="fk_message_sources_conversation_id_messages"):
        db_session.flush()
