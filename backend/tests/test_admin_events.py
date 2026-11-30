"""Owners' actions on people and data are logged, with ids and roles only: no emails or names."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import logging

import pytest

from tests.test_agents_api import create, s

pytestmark = pytest.mark.db


def test_role_changes_removals_and_deletions_are_logged_without_emails(s, caplog) -> None:
    workspace = f"/api/workspaces/{s.workspace}"
    agent = create(s.owner, s.url, name="Logged agent")["id"]
    with caplog.at_level(logging.INFO):
        assert s.owner.patch(
            f"{workspace}/members/{s.member_id}", json={"role": "owner"}
        ).is_success
        assert s.owner.patch(
            f"{workspace}/members/{s.member_id}", json={"role": "member"}
        ).is_success
        assert s.owner.delete(f"{s.url}/{agent}").status_code == 204
        assert s.owner.delete(f"{workspace}/members/{s.member_id}").status_code == 204
        assert s.owner.delete(workspace).status_code == 204
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("app.modules")]
    expected = [
        f"member role set (workspace={s.workspace} user={s.member_id} role=owner by={s.owner_id})",
        f"member role set (workspace={s.workspace} user={s.member_id} role=member by={s.owner_id})",
        f"agent deleted (workspace={s.workspace} agent={agent} by={s.owner_id})",
        f"member removed (workspace={s.workspace} user={s.member_id} by={s.owner_id})",
        f"workspace deleted (workspace={s.workspace} by={s.owner_id})",
    ]
    assert [line for line in lines if line in expected] == expected
    assert "@example.com" not in caplog.text and "Logged agent" not in caplog.text


def test_leaving_is_logged(s, caplog) -> None:
    with caplog.at_level(logging.INFO):
        assert s.member.post(f"/api/workspaces/{s.workspace}/leave").status_code == 204
    assert f"member left (workspace={s.workspace} user={s.member_id})" in caplog.text
