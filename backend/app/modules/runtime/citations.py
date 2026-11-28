"""Citation markers in an answer: [S1], or grouped as [S1, S2].

The person never sees one. While the answer streams, text that could still become a marker is
held back; a complete marker is removed and its ids recorded, anything else is passed on as it
was. Afterwards the server keeps only the ids it actually gave the model with this message, so a
source can never be invented. Answers are private: nothing here logs them.
"""

import re

# Long enough for a few grouped ids, short enough that a stray "[" never holds the stream for long.
MAX_MARKER_CHARACTERS = 32
_FULL = re.compile(r"\[S\d{1,3}(?:\s{0,2},\s{0,2}S\d{1,3})*\]")
# Text that a few more characters could still turn into a complete marker.
_PREFIX = re.compile(r"\[(?:S\d{0,3}(?:\s{0,2}(?:,\s{0,2}(?:S\d{0,3})?)?)*)?\Z")
_ID = re.compile(r"S(\d{1,3})")
_SPACES = " \t"


class MarkerFilter:
    """Feed it the answer piece by piece; what it returns may be shown. ``cited`` holds the ids
    of every marker it removed, in order, repeats included."""

    def __init__(self) -> None:
        self.cited: list[int] = []
        self._held = ""  # text that may be the start of a marker
        self._space = ""  # spaces before it, dropped with a marker so no gap is left

    def feed(self, text: str) -> str:
        shown: list[str] = []
        for character in text:
            self._read(character, shown)
        return "".join(shown)

    def finish(self) -> str:
        """The end of the answer: whatever was held back was not a marker."""
        rest, self._held, self._space = self._space + self._held, "", ""
        return rest

    def _read(self, character: str, shown: list[str]) -> None:
        if self._held:
            candidate = self._held + character
            if _FULL.fullmatch(candidate):
                self.cited.extend(int(number) for number in _ID.findall(candidate))
                self._held, self._space = "", ""
            elif len(candidate) <= MAX_MARKER_CHARACTERS and _PREFIX.match(candidate):
                self._held = candidate
            else:
                # Not a marker: let the bracket go and read what followed it again.
                shown.append(self._space + "[")
                self._held, self._space = "", ""
                for later in candidate[1:]:
                    self._read(later, shown)
        elif character == "[":
            self._held = character
        elif character in _SPACES:
            self._space += character
        else:
            shown.append(self._space + character)
            self._space = ""


def check(cited: list[int], given: int) -> tuple[list[int], int]:
    """The cited ids the model was given (S1 to S``given``), first citation first, and how many
    citations named any other id."""
    kept: list[int] = []
    dropped = 0
    for number in cited:
        if not 1 <= number <= given:
            dropped += 1
        elif number not in kept:
            kept.append(number)
    return kept, dropped
