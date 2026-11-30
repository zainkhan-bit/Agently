"""Deleting one's own account: after the password and a typed confirmation, for good. Workspaces
the person alone belongs to go with it; the last owner of a shared workspace is refused; usage rows
stay without the account (ADR-0005)."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid

import pytest
from sqlalchemy import func, select

from app.models import (
    Agent,
    Conversation,
    Membership,
    MemoryNote,
    UsageRecord,
    User,
    UserSession,
    Workspace,
)
from app.modules.usage import service as usage
from app.modules.usage.models import BUILDER
from tests.auth_helpers import PASSWORD, login, me
from tests.test_agents_api import s
from tests.test_conversations import c

pytestmark = pytest.mark.db

URL = "/api/auth/delete-account"
CONFIRM = "delete my account"


def delete_account(client, password=PASSWORD, confirm=CONFIRM):
    return client.post(URL, json={"password": password, "confirm": confirm})


def count(session, model, *where) -> int:
    session.rollback()
    return session.scalar(select(func.count()).select_from(model).where(*where))


def test_a_person_alone_in_their_workspace_deletes_everything(s, db_session) -> None:
    owner_id = uuid.UUID(s.owner_id)
    alone = s.owner.post("/api/workspaces", json={"name": "Only mine"})
    assert alone.status_code == 201, alone.text
    personal = [uuid.UUID(alone.json()["id"])]
    # The shared workspace has a member: make them an owner first, as the owner would.
    promoted = s.owner.patch(
        f"/api/workspaces/{s.workspace}/members/{s.member_id}", json={"role": "owner"}
    )
    assert promoted.status_code == 200, promoted.text
    usage.record(db_session, usage.Caller(uuid.UUID(s.workspace), owner_id), BUILDER, None)
    response = delete_account(s.owner)
    assert response.status_code == 204, response.text
    assert "agently_session=" in response.headers.get("set-cookie", "")
    assert me(s.owner).status_code == 401
    assert count(db_session, User, User.id == owner_id) == 0
    assert count(db_session, UserSession, UserSession.user_id == owner_id) == 0
    assert count(db_session, Membership, Membership.user_id == owner_id) == 0
    assert count(db_session, Workspace, Workspace.id.in_(personal)) == 0
    # The shared workspace and its other owner stay.
    assert count(db_session, Workspace, Workspace.id == uuid.UUID(s.workspace)) == 1
    (row,) = db_session.scalars(select(UsageRecord)).all()
    assert (row.user_id, row.user_ref) == (None, owner_id)
    assert login(s.owner, email="owner@example.com").status_code == 401


def test_the_last_owner_of_a_shared_workspace_is_refused(s, db_session) -> None:
    response = delete_account(s.owner)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "sole_owner")
    assert count(db_session, User, User.id == uuid.UUID(s.owner_id)) == 1
    assert me(s.owner).status_code == 200


def test_a_member_takes_their_conversations_and_notes_but_not_the_workspace(c, db_session):
    agent_url = c.agent_url
    note = c.member.post(f"{agent_url}/memory/notes", json={"text": "Mine"})
    assert note.status_code == 201
    made = c.member.post(c.url, json={"name": "Made by member", "instructions": "x"})
    assert made.status_code == 201
    member = uuid.UUID(c.member_id)
    assert delete_account(c.member).status_code == 204
    assert count(db_session, Conversation, Conversation.user_id == member) == 0
    assert count(db_session, MemoryNote, MemoryNote.user_id == member) == 0
    assert count(db_session, Workspace, Workspace.id == uuid.UUID(c.workspace)) == 1
    agent = db_session.get(Agent, uuid.UUID(made.json()["id"]), populate_existing=True)
    assert agent is not None and agent.created_by is None
    assert me(c.owner).status_code == 200


def test_a_wrong_password_deletes_nothing_and_counts_as_a_failed_login(s, db_session, configure):
    configure(login_limit_per_account=2)
    first = delete_account(s.member, password="not the password")
    assert (first.status_code, first.json()["error"]["code"]) == (403, "wrong_password")
    delete_account(s.member, password="not the password")
    third = delete_account(s.member)
    assert third.status_code == 429
    assert count(db_session, User, User.id == uuid.UUID(s.member_id)) == 1


@pytest.mark.parametrize(
    "body",
    [
        {"password": PASSWORD},
        {"password": PASSWORD, "confirm": "delete"},
        {"password": PASSWORD, "confirm": CONFIRM, "user_id": str(uuid.uuid4())},
    ],
)
def test_the_confirmation_must_be_typed_exactly(s, db_session, body) -> None:
    assert s.member.post(URL, json=body).status_code == 422
    assert count(db_session, User, User.id == uuid.UUID(s.member_id)) == 1


def test_signed_out_callers_delete_nothing(s, make_client) -> None:
    assert delete_account(make_client()).status_code == 401


def test_a_refusal_after_the_right_password_does_not_count_as_a_failed_login(s, configure) -> None:
    configure(login_limit_per_account_ip=2, login_limit_per_account=2)
    for _ in range(3):
        response = delete_account(s.owner)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "sole_owner")
    assert login(s.owner, email="owner@example.com").status_code == 200


def test_a_co_owned_workspace_stays(s, db_session) -> None:
    workspace = f"/api/workspaces/{s.workspace}"
    assert s.owner.patch(f"{workspace}/members/{s.member_id}", json={"role": "owner"}).is_success
    assert delete_account(s.member).status_code == 204
    assert count(db_session, Workspace, Workspace.id == uuid.UUID(s.workspace)) == 1
    assert count(db_session, Membership, Membership.workspace_id == uuid.UUID(s.workspace)) == 1


def test_the_files_of_deleted_workspaces_are_removed(s, monkeypatch) -> None:
    from app.modules.identity import service as identity
    from app.modules.workspaces import service as workspaces

    removed: list[list[str]] = []
    monkeypatch.setattr(workspaces, "leave_all_for_deletion", lambda db, user_id: ["stored-a"])
    monkeypatch.setattr(identity.knowledge_storage, "remove", lambda names: removed.append(names))
    assert delete_account(s.member).status_code == 204
    assert removed == [["stored-a"]]


def test_a_refused_deletion_removes_no_file(s, monkeypatch) -> None:
    from app.modules.identity import service as identity

    removed: list = []
    monkeypatch.setattr(identity.knowledge_storage, "remove", lambda names: removed.append(names))
    assert delete_account(s.owner).status_code == 409
    assert removed == []
