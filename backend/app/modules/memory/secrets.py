"""Recognise secrets in a note, so that they are refused rather than stored.

Patterns only: it lowers the chance of storing a secret, it does not guarantee it. Returns the
kind of secret, never the matched text, and never logs.
"""

import re
import unicodedata

CARD, PASSWORD, API_KEY, PRIVATE_KEY = "card", "password", "api_key", "private_key"

# 13 to 19 digits, with up to two spaces, tabs, dots or dashes between them.
_DIGIT_RUN = re.compile(r"(?<![\d.-])\d(?:[ \t.-]{0,2}\d){12,18}(?![\d.-])")
_SEPARATORS = re.compile(r"[ \t.-]")

# "password is x", "my password for gmail is x", "pw: x". Words other than "for", "to", "on" or
# "of" between the keyword and "is" mean it is talk about passwords ("password manager is great").
_PASSWORD = re.compile(
    r"\b(?:password|pass\s?word|passcode|passwd|pwd|pw|pin|pass\s?phrase)"
    r"(?:\s+(?:for|to|on|of)\s+\S+(?:\s+\S+)?)?\s*(?:\bis\b|=|:)\s*\S+"
    r"|\bpin\s*[:#]?\s*\d{4,8}\b",
    re.IGNORECASE,
)

_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")

_API_KEYS = [
    re.compile(pattern)
    for pattern in (
        r"\bAKIA[0-9A-Z]{16}\b",  # AWS access key id
        r"\bAIza[0-9A-Za-z_-]{30,}",  # Google API key
        r"\bgh[pousr]_[0-9A-Za-z]{30,}",  # GitHub tokens
        r"\bgithub_pat_[0-9A-Za-z_]{30,}",
        r"\bxox[abposr]-[0-9A-Za-z-]{10,}",  # Slack
        r"\b[sr]k_(?:live|test)_[0-9A-Za-z]{16,}",  # Stripe
        r"\bsk-[0-9A-Za-z_-]{20,}",  # provider API keys that start with "sk-"
        r"\beyJ[0-9A-Za-z_-]{8,}\.[0-9A-Za-z_-]{8,}\.[0-9A-Za-z_-]{8,}",  # JWT
    )
]
# "api key: <value>", "token = <value>", "secret is <value>" with a long value.
_LABELLED_KEY = re.compile(
    r"\b(?:api[\s_-]?key|access[\s_-]?key|token|secret)\s*(?:is|=|:)\s*[0-9A-Za-z_\-+/=.]{16,}",
    re.IGNORECASE,
)


def find_secret(text: str) -> str | None:
    """The kind of the first secret found, or None.

    Looks at the text with invisible format characters as spaces and look-alike characters folded
    (NFKC), so that a zero-width space or full-width letters cannot hide a secret.
    """
    text = "".join(
        " " if unicodedata.category(c) == "Cf" else c for c in unicodedata.normalize("NFKC", text)
    )
    if _PRIVATE_KEY.search(text):
        return PRIVATE_KEY
    if any(pattern.search(text) for pattern in _API_KEYS) or _LABELLED_KEY.search(text):
        return API_KEY
    if _PASSWORD.search(text):
        return PASSWORD
    if any(_luhn(_SEPARATORS.sub("", run.group())) for run in _DIGIT_RUN.finditer(text)):
        return CARD
    return None


def _luhn(digits: str) -> bool:
    total = 0
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0
