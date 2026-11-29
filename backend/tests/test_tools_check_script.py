"""The real-provider tools check judges answers the way the owner would read them."""

from datetime import datetime

import pytest

from scripts import tools_check
from scripts.tools_check import has_number, mentions_date

DAY = datetime(2026, 11, 30)


@pytest.mark.parametrize(
    "text",
    ["1234 × 5678 = 7,006,652.", "The product is 7006652", "It comes to 7 006 652."],
)
def test_the_product_counts_with_or_without_separators(text: str) -> None:
    assert has_number(text, 7006652)


def test_a_wrong_product_fails() -> None:
    assert not has_number("It is 7,006,625.", 7006652)


@pytest.mark.parametrize(
    "text",
    [
        "Today in Tokyo it is Monday, 30 November 2026.",
        "It's November 30, 2026 in Tokyo.",
        "The date in Tokyo is 2026-11-30.",
        "In Tokyo it is Nov 30.",
    ],
)
def test_the_date_counts_in_common_forms(text: str) -> None:
    assert mentions_date(text, DAY)


@pytest.mark.parametrize("text", ["It is November 29 in Tokyo.", "I cannot know the date."])
def test_a_wrong_or_missing_date_fails(text: str) -> None:
    assert not mentions_date(text, DAY)


def test_nothing_is_sent_once_the_allowance_is_spent(monkeypatch, capsys) -> None:
    monkeypatch.setattr(tools_check, "calls_made", lambda: 13)
    assert tools_check.ask(None, "/chats", "gemini_free", "hi", {"start": 10, "max": 3}) is None
    assert "not sent: 3 calls already made" in capsys.readouterr().out


def test_the_allowance_is_at_most_three_calls() -> None:
    assert tools_check.MAX_CALLS == 3


def test_without_send_nothing_is_sent(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["tools_check"])
    monkeypatch.setattr(tools_check, "run", lambda *a: (_ for _ in ()).throw(AssertionError()))
    assert tools_check.main() == 0
    assert "Nothing was sent" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("cap", "fits"), [(None, False), (0, False), (1, True), (2, True), (3, False)]
)
def test_the_server_cap_must_keep_one_answer_within_the_allowance(cap, fits) -> None:
    assert tools_check.cap_fits(cap, 3) is fits


def test_send_is_refused_without_a_fitting_server_cap(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["tools_check", "--send"])
    monkeypatch.setattr(tools_check, "run", lambda *a: (_ for _ in ()).throw(AssertionError()))
    assert tools_check.main() == 2
    assert "Not sent" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["tools_check", "--send", "--server-cap", "3"])
    assert tools_check.main() == 2
