"""Choosing an agent's tools through the agent API, and the list of tools a member can enable."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import uuid
from types import MappingProxyType

import pytest
from sqlalchemy import select

from app.models import AgentVersion
from app.modules.tools import registry
from tests.test_agent_versions import history, roll_back
from tests.test_agents_api import code, count, create, s

pytestmark = pytest.mark.db


@pytest.fixture
def t(s, fake_tools):
    s.agent = create(s.member, s.url)
    s.one = f"{s.url}/{s.agent['id']}"
    return s


def edit(client, one, version, **fields):
    return client.patch(one, json={"version": version, **fields})


def test_an_agent_starts_with_no_tools(t) -> None:
    assert t.agent["tools"] == []


def test_a_member_enables_a_tool_and_a_new_version_records_it(t) -> None:
    response = edit(t.member, t.one, 1, tools=["echo"])
    assert response.status_code == 200, response.text
    assert (response.json()["tools"], response.json()["version"]) == (["echo"], 2)
    assert t.member.get(t.one).json()["tools"] == ["echo"]
    newest = history(t.member, t.one)["items"][0]
    assert newest["changed"] == ["tools"]
    assert t.member.get(f"{t.one}/versions/{newest['id']}").json()["tools"] == ["echo"]


def test_tools_are_kept_once_and_in_order(t) -> None:
    response = edit(t.member, t.one, 1, tools=["other", "echo", "other"])
    assert response.json()["tools"] == ["echo", "other"]


def test_tools_can_be_chosen_when_creating(t) -> None:
    assert create(t.member, t.url, tools=["echo"])["tools"] == ["echo"]


@pytest.mark.parametrize(
    "tools",
    [["shell"], ["echo", "nope"], [f"t{i}" for i in range(11)], "echo", [5], None],
)
def test_only_registry_tools_that_need_no_approval_can_be_enabled(t, db_session, tools) -> None:
    response = edit(t.member, t.one, 1, tools=tools)
    assert response.status_code == 422, response.text
    assert count(db_session, AgentVersion) == 1


def test_an_outdated_edit_of_tools_is_refused(t) -> None:
    edit(t.member, t.one, 1, name="Renamed")
    response = edit(t.member, t.one, 1, tools=["echo"])
    assert (response.status_code, code(response)) == (409, "version_conflict")


def test_rolling_back_restores_the_older_versions_tools(t) -> None:
    edit(t.member, t.one, 1, tools=["echo"])
    response = roll_back(t.member, t.one, 1, 2)
    assert response.status_code == 200, response.text
    assert (response.json()["tools"], response.json()["version"]) == ([], 3)
    assert roll_back(t.member, t.one, 2, 3).json()["tools"] == ["echo"]


def test_a_version_naming_a_removed_tool_reads_but_cannot_be_restored(t, monkeypatch) -> None:
    edit(t.member, t.one, 1, tools=["echo"])
    edit(t.member, t.one, 2, tools=[])
    tools = dict(registry.get_registry())
    del tools["echo"]
    monkeypatch.setattr(registry, "_TOOLS", MappingProxyType(tools))
    page = history(t.member, t.one)["items"]
    old = next(item for item in page if item["number"] == 2)
    assert t.member.get(f"{t.one}/versions/{old['id']}").json()["tools"] == ["echo"]
    response = roll_back(t.member, t.one, 2, 3)
    assert (response.status_code, code(response)) == (409, "version_invalid")


def test_duplicating_an_agent_copies_its_tools(t) -> None:
    edit(t.member, t.one, 1, tools=["echo"])
    copy = t.member.post(f"{t.one}/duplicate")
    assert copy.status_code == 201, copy.text
    assert copy.json()["tools"] == ["echo"]


def test_members_see_the_tools_they_can_enable(t) -> None:
    workspace = f"/api/workspaces/{t.workspace}/tools"
    response = t.member.get(workspace)
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["name"] for item in items] == ["big", "boom", "danger", "echo", "other", "slow"]
    assert {item["risk"] for item in items if item["name"] == "danger"} == {"sensitive"}
    assert set(items[0]) == {"name", "description", "risk"}
    assert t.outsider.get(workspace).status_code == 404


def test_without_test_tools_the_built_in_tools_are_listed(s) -> None:
    response = s.member.get(f"/api/workspaces/{s.workspace}/tools")
    items = response.json()["items"]
    assert [(item["name"], item["risk"]) for item in items] == [
        ("calculator", "low"),
        ("current_time", "low"),
        ("save_memory_note", "sensitive"),
    ]


def test_a_sensitive_tool_can_be_enabled(t) -> None:
    response = edit(t.member, t.one, 1, tools=["danger"])
    assert response.status_code == 200, response.text
    assert response.json()["tools"] == ["danger"]
