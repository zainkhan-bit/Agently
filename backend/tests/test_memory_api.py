"""Memory over HTTP: privacy, the switch, caps, secrets, saving from a message, deletion."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import logging
import uuid

import pytest

from app.models import MemoryNote
from tests.test_agent_concurrency import lock_workspace, shared
from tests.test_agents_api import code, count, create, s
from tests.test_conversations import store
from tests.test_workspace_concurrency import factory, race, two_owners

pytestmark = pytest.mark.db

CARD = "4111 1111 1111 1111"


@pytest.fixture
def m(s, db_session):
    """An agent; its member has a conversation with one message of theirs and one answer."""
    s.agent = uuid.UUID(create(s.owner, s.url)["id"])
    s.agent_url = f"{s.url}/{s.agent}"
    s.memory = f"{s.agent_url}/memory"
    s.notes = f"{s.memory}/notes"
    chat = s.member.post(f"{s.agent_url}/conversations")
    assert chat.status_code == 201
    s.chat_id = uuid.UUID(chat.json()["id"])
    s.chat = f"{s.agent_url}/conversations/{s.chat_id}"
    store(db_session, s, content="I like bullet points")
    store(db_session, s, "assistant", "Noted", 1)
    return s


def add(client, notes, text="prefers answers in bullet points"):
    return client.post(notes, json={"text": text})


def memory(client, url) -> dict:
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_member_adds_lists_edits_and_deletes_their_notes(m) -> None:
    empty = memory(m.member, m.memory)
    assert empty == {"enabled": True, "max_notes": 30, "max_chars": 300, "notes": []}

    created = add(m.member, m.notes, "  prefers short answers  ")
    assert created.status_code == 201
    note = created.json()
    assert note["text"] == "prefers short answers"
    assert (note["from_conversation"], note["from_sequence"]) == (None, None)

    edited = m.member.patch(f"{m.notes}/{note['id']}", json={"text": "prefers bullet points"})
    assert (edited.status_code, edited.json()["text"]) == (200, "prefers bullet points")
    assert [n["text"] for n in memory(m.member, m.memory)["notes"]] == ["prefers bullet points"]

    assert m.member.delete(f"{m.notes}/{note['id']}").status_code == 204
    assert memory(m.member, m.memory)["notes"] == []
    assert m.member.delete(f"{m.notes}/{note['id']}").status_code == 404


def test_responses_are_never_cached(m) -> None:
    assert m.member.get(m.memory).headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("reader", ["owner", "member"])
def test_teammates_see_and_touch_none_of_each_others_notes(m, reader) -> None:
    """AE1: the workspace owner is no exception."""
    writer = "owner" if reader == "member" else "member"
    theirs = add(getattr(m, writer), m.notes, "my private preference").json()
    client = getattr(m, reader)

    assert memory(client, m.memory)["notes"] == []
    assert client.patch(f"{m.notes}/{theirs['id']}", json={"text": "x"}).status_code == 404
    assert client.delete(f"{m.notes}/{theirs['id']}").status_code == 404
    assert client.delete(m.notes).status_code == 204  # deletes only the caller's own
    assert client.put(f"{m.memory}/settings", json={"enabled": False}).status_code == 200

    mine = memory(getattr(m, writer), m.memory)
    assert [n["text"] for n in mine["notes"]] == ["my private preference"]
    assert mine["enabled"] is True


def test_memory_off_keeps_notes_editable_but_refuses_new_ones(m) -> None:
    """AE2."""
    note = add(m.member, m.notes).json()
    off = m.member.put(f"{m.memory}/settings", json={"enabled": False})
    assert (off.status_code, off.json()["enabled"]) == (200, False)
    assert len(off.json()["notes"]) == 1

    refused = add(m.member, m.notes, "another")
    assert (refused.status_code, code(refused)) == (409, "memory_off")
    from_message = m.member.post(f"{m.chat}/remember", json={"sequence": 1, "text": "x"})
    assert code(from_message) == "memory_off"
    assert m.member.patch(f"{m.notes}/{note['id']}", json={"text": "edited"}).status_code == 200
    assert m.member.delete(f"{m.notes}/{note['id']}").status_code == 204

    on = m.member.put(f"{m.memory}/settings", json={"enabled": True})
    assert on.json()["enabled"] is True
    assert add(m.member, m.notes).status_code == 201


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        (f"my card is {CARD}", "card"),
        ("my password is hunter2", "password"),
        ("token: gh" + "p_aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789", "api_key"),
    ],
)
def test_a_secret_is_refused_without_repeating_it(m, db_session, caplog, text, kind) -> None:
    """AE3, also on edit and when saving from a message."""
    caplog.set_level(logging.DEBUG)
    note = add(m.member, m.notes, "harmless").json()
    responses = [
        add(m.member, m.notes, text),
        m.member.patch(f"{m.notes}/{note['id']}", json={"text": text}),
        m.member.post(f"{m.chat}/remember", json={"sequence": 1, "text": text}),
    ]
    for response in responses:
        assert (response.status_code, code(response)) == (422, "memory_secret")
        assert response.json()["error"]["details"] == {"kind": kind}
        assert text not in response.text and text.split()[-1] not in response.text
    assert text.split()[-1] not in caplog.text
    assert [n["text"] for n in memory(m.member, m.memory)["notes"]] == ["harmless"]


def test_caps_on_count_and_length(m, configure) -> None:
    """AE4, with smaller caps from the settings."""
    configure(memory_notes_per_agent=2, memory_note_max_chars=10)
    assert memory(m.member, m.memory)["max_notes"] == 2
    first = add(m.member, m.notes, "a" * 10).json()
    long = add(m.member, m.notes, "a" * 11)
    assert (long.status_code, code(long)) == (422, "memory_note_too_long")
    assert "10 characters" in long.json()["error"]["message"]
    edit = m.member.patch(f"{m.notes}/{first['id']}", json={"text": "b" * 11})
    assert code(edit) == "memory_note_too_long"
    assert add(m.member, m.notes, "second").status_code == 201
    full = add(m.member, m.notes, "third")
    assert (full.status_code, code(full)) == (409, "memory_limit")
    assert "2 notes" in full.json()["error"]["message"]


def test_the_default_caps_are_30_notes_of_300_characters(m) -> None:
    for number in range(30):
        assert add(m.member, m.notes, f"note {number}").status_code == 201
    assert code(add(m.member, m.notes, "one more")) == "memory_limit"


def test_a_300_character_note_is_accepted_and_301_refused(m) -> None:
    assert add(m.member, m.notes, "x" * 300).status_code == 201
    assert code(add(m.member, m.notes, "x" * 301)) == "memory_note_too_long"


@pytest.mark.parametrize("text", ["", "   ", "​", "bad\x00text"])
def test_an_empty_or_invalid_note_is_refused(m, text) -> None:
    response = add(m.member, m.notes, text)
    assert (response.status_code, code(response)) == (422, "memory_note_invalid")


def test_saving_from_ones_own_message_records_where_it_came_from(m) -> None:
    saved = m.member.post(f"{m.chat}/remember", json={"sequence": 1, "text": "likes bullets"})
    assert saved.status_code == 201, saved.text
    note = saved.json()
    assert (note["from_conversation"], note["from_sequence"]) == (str(m.chat_id), 1)
    assert memory(m.member, m.memory)["notes"] == [note]


@pytest.mark.parametrize("sequence", [2, 3])
def test_an_answer_or_a_missing_message_cannot_be_saved(m, sequence) -> None:
    """AE5: the model's own answer is never a source of memory."""
    response = m.member.post(f"{m.chat}/remember", json={"sequence": sequence, "text": "x"})
    assert (response.status_code, code(response)) == (422, "memory_source_invalid")


def test_another_persons_conversation_cannot_be_saved_from(m) -> None:
    """AE5: the owner, a teammate, gets the same 404 as for a conversation that does not exist."""
    theirs = m.owner.post(f"{m.chat}/remember", json={"sequence": 1, "text": "x"})
    missing = m.owner.post(
        f"{m.agent_url}/conversations/{uuid.uuid4()}/remember", json={"sequence": 1, "text": "x"}
    )
    assert theirs.status_code == missing.status_code == 404
    assert theirs.json()["error"]["code"] == missing.json()["error"]["code"]


def test_a_conversation_of_another_agent_cannot_be_saved_from(m) -> None:
    other = create(m.owner, m.url, name="Other")["id"]
    response = m.member.post(
        f"{m.url}/{other}/conversations/{m.chat_id}/remember", json={"sequence": 1, "text": "x"}
    )
    assert response.status_code == 404


def test_delete_all_deletes_every_note_of_the_caller_on_this_agent(m, db_session) -> None:
    other = create(m.owner, m.url, name="Other")["id"]
    for _ in range(3):
        add(m.member, m.notes)
    add(m.member, f"{m.url}/{other}/memory/notes")
    add(m.owner, m.notes)
    assert m.member.delete(m.notes).status_code == 204
    assert memory(m.member, m.memory)["notes"] == []
    assert count(db_session, MemoryNote) == 2


@pytest.mark.parametrize("delete_notes", [False, True])
def test_deleting_a_conversation_keeps_or_deletes_its_notes(m, db_session, delete_notes) -> None:
    """AE7."""
    for text in ("first", "second"):
        m.member.post(f"{m.chat}/remember", json={"sequence": 1, "text": text})
    typed = add(m.member, m.notes, "typed").json()
    other = m.member.post(f"{m.agent_url}/conversations").json()["id"]
    store(db_session, m, content="elsewhere", conversation_id=uuid.UUID(other))
    elsewhere = m.member.post(
        f"{m.agent_url}/conversations/{other}/remember", json={"sequence": 1, "text": "other"}
    ).json()

    params = {"delete_notes": "true"} if delete_notes else {}
    assert m.member.delete(m.chat, params=params).status_code == 204

    notes = {n["text"]: n for n in memory(m.member, m.memory)["notes"]}
    expected = {"typed", "other"} | (set() if delete_notes else {"first", "second"})
    assert set(notes) == expected
    assert notes["typed"]["id"] == typed["id"]
    assert notes["other"]["from_conversation"] == elsewhere["from_conversation"]
    if not delete_notes:
        assert (notes["first"]["from_conversation"], notes["first"]["from_sequence"]) == (
            None,
            None,
        )


def test_simultaneous_saves_cannot_pass_the_cap(factory, shared, configure) -> None:
    clients, _, workspace_id, url, agent = shared
    configure(memory_notes_per_agent=1)
    notes = f"{url}/{agent}/memory/notes"
    responses = race(factory, lock_workspace(workspace_id), [lambda: add(clients[0], notes)] * 2)
    assert sorted(r.status_code for r in responses) == [201, 409]


def test_unknown_fields_are_refused(m) -> None:
    response = m.member.post(m.notes, json={"text": "x", "user_id": str(uuid.uuid4())})
    assert response.status_code == 422
