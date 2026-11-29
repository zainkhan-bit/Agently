"""Secrets that must never be stored as memory, and ordinary notes that must not be refused."""

import pytest

from app.modules.memory.secrets import find_secret


@pytest.mark.parametrize(
    "text",
    [
        "my card is 4111 1111 1111 1111",
        "card: 4111-1111-1111-1111",
        "amex 378282246310005 expires soon",
        "5555555555554444",
    ],
)
def test_card_numbers_are_found(text: str) -> None:
    assert find_secret(text) == "card"


@pytest.mark.parametrize(
    "text",
    [
        "order 1234567812345678 shipped",  # 16 digits, fails the Luhn check
        "call me on +92 300 1234567",
        "I was born in 1990 and moved in 2015",
    ],
)
def test_numbers_that_are_not_cards_pass(text: str) -> None:
    assert find_secret(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "my password is hunter2",
        "Password: x9!kq",
        "pin = 4821",
        "the wifi passcode is sunflower77",
        "pwd: abc123",
        "my passphrase is correct horse battery",
    ],
)
def test_passwords_are_found(text: str) -> None:
    assert find_secret(text) == "password"


@pytest.mark.parametrize(
    "text",
    [
        "I forgot my password yesterday",
        "I use a password manager",
        "remind me to change passwords monthly",
        "my PIN code stays private",
    ],
)
def test_talking_about_passwords_passes(text: str) -> None:
    assert find_secret(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "AKIAIOSFODNN7EXAMPLE",
        "key AI" + "zaSyA1b2C3d4E5f6G7h8I9j0KlMnOpQrStUvW",
        "gh" + "p_aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789",
        "github" + "_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz",
        "xo" + "xb-1234567890-abcdefghijkl",
        "sk" + "_live_51HabcdefghijklmnopQRST",
        "use sk-proj-abcdefghijklmnopqrstuvwx for it",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        "api token: 9f8e7d6c5b4a39281706f5e4",
        "my secret = Zm9vYmFyYmF6cXV4MTIzNDU2",
    ],
)
def test_api_keys_and_tokens_are_found(text: str) -> None:
    assert find_secret(text) == "api_key"


def test_private_keys_are_found() -> None:
    assert find_secret("-----BEGIN RSA PRIVATE KEY-----\nMIIEow") == "private_key"
    assert find_secret("-----BEGIN OPENSSH PRIVATE KEY-----") == "private_key"


@pytest.mark.parametrize(
    "text",
    [
        "I prefer answers in bullet points",
        "I work at a bakery in Lahore and speak Urdu and English",
        "call our API with a token from the settings page",
        "the secret to good bread is patience",
        "my skills: sk-ating and skiing",
        "",
    ],
)
def test_ordinary_notes_pass(text: str) -> None:
    assert find_secret(text) is None


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("password\u200bis hunter2", "password"),  # a zero-width space between the words
        ("4111\u200b1111\u200b1111\u200b1111", "card"),
        ("my password for gmail is hunter2", "password"),
        ("pw: x9!kq", "password"),
        ("PIN 4821", "password"),
        ("pass word: abc", "password"),
        ("4111  1111  1111  1111", "card"),  # double spaces
        ("4111.1111.1111.1111", "card"),
        ("-----BEGIN PGP PRIVATE KEY BLOCK-----", "private_key"),
        ("ｐａｓｓｗｏｒｄ is hunter2", "password"),  # full-width letters
    ],
)
def test_disguised_secrets_are_found(text: str, kind: str) -> None:
    assert find_secret(text) == kind


@pytest.mark.parametrize(
    "text",
    ["my password manager is great", "the PIN code is printed on the card", "PIN pad broken"],
)
def test_more_talk_about_passwords_passes(text: str) -> None:
    assert find_secret(text) is None
