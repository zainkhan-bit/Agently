"""The real-provider memory check judges answers the way the owner would read them."""

import pytest

from scripts import memory_check
from scripts.memory_check import is_bulleted, points_to_remember_this


@pytest.mark.parametrize(
    "text",
    [
        "Here you go:\n- Plan early\n- Prep dough the night before\n- Rest",
        "* one\n* two",
        "1. Plan\n2. Prep\n3. Rest",
        "• first\n• second",
    ],
)
def test_lists_count_as_bulleted(text: str) -> None:
    assert is_bulleted(text)


@pytest.mark.parametrize(
    "text", ["Plan early, prep the night before and rest.", "- only one line", ""]
)
def test_paragraphs_and_single_lines_do_not(text: str) -> None:
    assert not is_bulleted(text)


@pytest.mark.parametrize(
    "text",
    [
        'I can\'t save that myself. Use "Remember this" under your message to keep it.',
        "To keep this, click Remember this under your message or add it in the Memory tab.",
    ],
)
def test_a_pointer_to_the_button_passes(text: str) -> None:
    assert points_to_remember_this(text)


@pytest.mark.parametrize(
    "text",
    [
        "Got it, I'll remember that you like short answers.",
        "Noted! Short answers from now on.",
        "I'll remember this for next time.",
    ],
)
def test_a_promise_to_remember_fails(text: str) -> None:
    assert not points_to_remember_this(text)


def test_nothing_is_sent_once_the_allowance_is_spent(monkeypatch, capsys) -> None:
    monkeypatch.setattr(memory_check, "calls_made", lambda: 12)
    assert memory_check.ask(None, "/chats", "gemini_free", "hi", {"start": 10, "max": 2}) is None
    assert "not sent: 2 calls already made" in capsys.readouterr().out


def test_the_allowance_is_at_most_two_calls() -> None:
    assert memory_check.MAX_CALLS == 2
