"""Citation markers: held back while an answer streams, checked against what the model was given."""

import time

import pytest

from app.modules.runtime.citations import MarkerFilter, check


def run(*pieces: str) -> tuple[str, list[int], list[str]]:
    """What the person sees, the ids cited in order, and each piece as streamed."""
    markers = MarkerFilter()
    streamed = [markers.feed(piece) for piece in pieces] + [markers.finish()]
    return "".join(streamed), markers.cited, streamed


def test_a_marker_is_swallowed_and_recorded() -> None:
    text, cited, _ = run("Delivery takes 3 to 5 days [S1]. Thanks.")
    assert text == "Delivery takes 3 to 5 days. Thanks."
    assert cited == [1]


@pytest.mark.parametrize(
    "pieces",
    [("days [S", "1] more"), ("days [", "S1", "] more"), ("days ", "[S1", "]", " more")],
)
def test_a_marker_split_across_pieces_is_never_streamed(pieces) -> None:
    text, cited, streamed = run(*pieces)
    assert text == "days more"
    assert cited == [1]
    assert not any("[" in piece or "S1" in piece for piece in streamed)


@pytest.mark.parametrize("marker", ["[S1, S2]", "[S1,S2]", "[S1][S2]", "[S1] [S2]"])
def test_grouped_and_repeated_markers_record_every_id(marker) -> None:
    text, cited, _ = run(f"Both apply {marker}.")
    assert text == "Both apply."
    assert cited == [1, 2]


def test_a_grouped_marker_split_across_pieces() -> None:
    text, cited, streamed = run("x [S1,", " S", "12] y")
    assert (text, cited) == ("x y", [1, 12])
    assert not any("[" in piece for piece in streamed)


@pytest.mark.parametrize(
    "text",
    [
        "See [Section 2] and [S] or [S1 two] or [s1].",
        "An array a[1] and [ alone",
        "Ends with [S",
        "Ends with [S1",
        "[S1234]",
        "line\n[x]",
    ],
)
def test_other_brackets_are_streamed_unchanged(text) -> None:
    shown, cited, _ = run(text)
    assert shown == text
    assert cited == []


def test_brackets_split_across_pieces_come_out_unchanged() -> None:
    assert run("a [Sec", "tion] b")[0] == "a [Section] b"


def test_a_lone_bracket_cannot_hold_back_the_stream() -> None:
    _, _, streamed = run("[S1, " + "S1, " * 40, "rest")
    assert "S1, S1" in "".join(streamed[:2])  # given up long before the end


def test_a_newline_before_a_marker_is_kept() -> None:
    assert run("one\n[S1]two")[0] == "one\ntwo"


def test_only_given_ids_survive_and_the_rest_are_counted() -> None:
    assert check([2, 1, 2, 7, 0, 7], given=2) == ([2, 1], 3)
    assert check([], given=0) == ([], 0)
    assert check([1], given=0) == ([], 1)


@pytest.mark.parametrize("filler", [" " * 28, ",  " * 9, "\n" * 28, ", S1 " * 5])
def test_text_that_almost_looks_like_markers_is_filtered_quickly(filler) -> None:
    started = time.monotonic()
    text, cited, _ = run(("[S1" + filler + "x") * 1_000)
    assert time.monotonic() - started < 2
    assert cited == []
    assert text.count("x") == 1_000
