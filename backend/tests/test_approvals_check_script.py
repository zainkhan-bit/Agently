"""The real-provider approvals check picks the requests the way the owner would."""

from scripts import approvals_check
from scripts.approvals_check import split


def test_the_metric_request_is_found_and_the_rest_kept_apart() -> None:
    asked = [
        {"id": "1", "summary": "Save this note to your memory: favourite bread is rye"},
        {"id": "2", "summary": "Save this note to your memory: prefers Metric units"},
    ]
    metric, others = split(asked)
    assert metric["id"] == "2"
    assert [other["id"] for other in others] == ["1"]


def test_without_a_metric_request_all_are_others() -> None:
    metric, others = split([{"id": "1", "summary": "likes rye"}])
    assert metric is None and len(others) == 1


def test_nothing_is_sent_once_the_allowance_is_spent(monkeypatch, capsys) -> None:
    monkeypatch.setattr(approvals_check, "calls_made", lambda: 12)
    assert approvals_check.stream(None, "/x", None, {"start": 10, "max": 2}) is None
    assert "not sent: 2 calls already made" in capsys.readouterr().out


def test_the_allowance_is_at_most_two_calls() -> None:
    assert approvals_check.MAX_CALLS == 2


def test_without_send_nothing_is_sent(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["approvals_check"])
    monkeypatch.setattr(approvals_check, "run", lambda *a: (_ for _ in ()).throw(AssertionError()))
    assert approvals_check.main() == 0
    assert "Nothing was sent" in capsys.readouterr().out
