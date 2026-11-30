"""Turnstile: signup always needs the human check; login only after repeated failures.

Cloudflare is never called: its test secrets are answered locally, and the real path runs
against a fake ``httpx.post``.
"""

import httpx
import pytest
from sqlalchemy import func, select

from app.models import User
from app.modules.identity import captcha
from tests.auth_helpers import PASSWORD, register

pytestmark = pytest.mark.db

REAL_SECRET = "0x4AAAAAAA" + "s" * 25
# Cloudflare's answer for a token solved on our signup page (ALLOWED_ORIGINS is localhost).
PASSED = {"success": True, "action": "signup", "hostname": "localhost"}


def register_with(client, token, email="a@example.com"):
    body = {"email": email, "password": PASSWORD, "accept_terms": True}
    if token is not None:
        body["captcha_token"] = token
    return client.post("/api/auth/register", json=body)


def login_with(client, token, password=PASSWORD, email="a@example.com"):
    body = {"email": email, "password": password, "captcha_token": token}
    return client.post("/api/auth/login", json=body)


def accounts(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(User))


def error(response) -> str:
    return response.json()["error"]["code"]


class FakeCloudflare:
    """Stands in for httpx.post; records what was sent."""

    def __init__(self, answer):
        self.answer = answer
        self.sent: list[dict] = []

    def __call__(self, url, data, timeout):
        self.sent.append({"url": url, "timeout": timeout, **data})
        if isinstance(self.answer, Exception):
            raise self.answer
        request = httpx.Request("POST", url)
        if isinstance(self.answer, httpx.Response):
            self.answer.request = request
            return self.answer
        return httpx.Response(200, json=self.answer, request=request)


@pytest.fixture
def cloudflare(configure, monkeypatch):
    configure(turnstile_secret_key=REAL_SECRET)

    def use(answer) -> FakeCloudflare:
        fake = FakeCloudflare(answer)
        monkeypatch.setattr(captcha.httpx, "post", fake)
        return fake

    return use


# --- signup -------------------------------------------------------------------------------------


@pytest.mark.parametrize("token", [None, ""])
def test_signup_without_a_token_is_refused(api, db_session, token) -> None:
    response = register_with(api, token)
    assert response.status_code == 400
    assert error(response) == "captcha_required"
    assert accounts(db_session) == 0


def test_signup_with_the_test_token_passes_outside_production(api) -> None:
    assert register_with(api, captcha.TEST_TOKEN).status_code == 201


@pytest.mark.parametrize("secret", [captcha.TEST_SECRET_FAILS, captcha.TEST_SECRET_TOKEN_SPENT])
def test_cloudflare_failing_test_secrets_fail(configure, api, db_session, secret) -> None:
    configure(turnstile_secret_key=secret)
    response = register_with(api, captcha.TEST_TOKEN)
    assert (response.status_code, error(response)) == (400, "captcha_failed")
    assert accounts(db_session) == 0


def test_a_token_too_long_is_refused_before_any_call(cloudflare, api) -> None:
    fake = cloudflare(PASSED)
    response = register_with(api, "x" * 2049)
    assert response.status_code == 422
    assert fake.sent == []


def test_signup_verifies_the_token_with_cloudflare(cloudflare, make_client) -> None:
    fake = cloudflare(PASSED)
    response = register_with(make_client("198.51.100.7"), "token-from-widget")
    assert response.status_code == 201
    assert fake.sent == [
        {
            "url": captcha.SITEVERIFY_URL,
            "timeout": captcha.TIMEOUT_SECONDS,
            "secret": REAL_SECRET,
            "response": "token-from-widget",
            "remoteip": "198.51.100.7",
        }
    ]


@pytest.mark.parametrize(
    ("answer", "status", "code"),
    [
        # Solved for another action, or on another site.
        ({**PASSED, "action": "login"}, 400, "captcha_failed"),
        ({**PASSED, "hostname": "evil.example"}, 400, "captcha_failed"),
        ({"success": True}, 400, "captcha_failed"),
        ({"success": False, "error-codes": ["invalid-input-response"]}, 400, "captcha_failed"),
        ({"success": False, "error-codes": ["timeout-or-duplicate"]}, 400, "captcha_failed"),
        ({**PASSED, "success": "true"}, 400, "captcha_failed"),
        (["success"], 400, "captcha_failed"),
        # Our secret is wrong: trying again cannot help the person.
        ({"success": False, "error-codes": ["invalid-input-secret"]}, 503, "captcha_unavailable"),
        # Cloudflare cannot answer: fail closed.
        (httpx.ConnectTimeout("slow"), 503, "captcha_unavailable"),
        (httpx.ConnectError("down"), 503, "captcha_unavailable"),
        (httpx.Response(500, text="oops"), 503, "captcha_unavailable"),
        (httpx.Response(200, text="not json"), 503, "captcha_unavailable"),
    ],
)
def test_signup_refused_unless_cloudflare_says_success(
    cloudflare, api, db_session, answer, status, code
) -> None:
    cloudflare(answer)
    response = register_with(api, "token-from-widget")
    assert (response.status_code, error(response)) == (status, code)
    assert accounts(db_session) == 0


def test_a_refused_check_logs_no_token(cloudflare, api, caplog) -> None:
    cloudflare({"success": False})
    with caplog.at_level("INFO"):
        register_with(api, "secret-looking-token")
    assert "secret-looking-token" not in caplog.text
    assert REAL_SECRET not in caplog.text
    assert "signup_captcha_refused" in caplog.text


def test_a_full_beta_does_not_call_cloudflare(cloudflare, configure, api) -> None:
    fake = cloudflare(PASSED)
    configure(max_accounts=0)
    assert error(register_with(api, "token")) == "signup_full"
    assert fake.sent == []


# --- login --------------------------------------------------------------------------------------


@pytest.fixture
def account(configure, api):
    configure(login_captcha_after_failures=2)
    register(api)
    return api


def fail_twice(client, email="a@example.com") -> None:
    for _ in range(2):
        assert login_with(client, None, password="wrong password!", email=email).status_code == 401


def test_login_needs_no_check_before_failures(account, make_client) -> None:
    assert login_with(make_client(), None).status_code == 200


def test_login_needs_the_check_after_repeated_failures(account, make_client) -> None:
    client = make_client()
    fail_twice(client)

    refused = login_with(client, None)
    assert (refused.status_code, error(refused)) == (400, "captcha_required")

    assert login_with(client, captcha.TEST_TOKEN).status_code == 200
    # A success clears the account's failures: no check next time from another network. (This
    # network's failures stay: they may be guesses at other accounts.)
    assert login_with(make_client("198.51.100.20"), None).status_code == 200


def test_failures_from_another_network_count_for_the_account(account, make_client) -> None:
    fail_twice(make_client("198.51.100.1"))
    response = login_with(make_client("198.51.100.2"), None)
    assert error(response) == "captcha_required"


def test_failures_on_other_accounts_count_for_the_network(account, make_client) -> None:
    client = make_client("198.51.100.9")
    fail_twice(client, email="nobody@example.com")
    assert error(login_with(client, None)) == "captcha_required"
    # Another network is not affected.
    assert login_with(make_client("198.51.100.10"), None).status_code == 200


def test_requests_refused_for_the_check_use_up_no_attempts(account, configure, make_client) -> None:
    configure(login_limit_per_account_ip=3)
    client = make_client()
    fail_twice(client)
    for _ in range(5):
        assert error(login_with(client, None)) == "captcha_required"
    # Still one attempt left under the limit of 3.
    assert login_with(client, captcha.TEST_TOKEN).status_code == 200


def test_a_failed_check_on_login_is_refused(account, configure, make_client) -> None:
    client = make_client()
    fail_twice(client)
    configure(turnstile_secret_key=captcha.TEST_SECRET_FAILS)
    response = login_with(client, captcha.TEST_TOKEN)
    assert (response.status_code, error(response)) == (400, "captcha_failed")


def test_checks_sent_to_cloudflare_are_limited_per_network(
    account, cloudflare, configure, make_client
):
    fake = cloudflare({"success": False})
    configure(captcha_check_limit_per_ip=2)
    client = make_client("198.51.100.30")  # the signup's check counted on the default network
    fail_twice(client)
    for _ in range(2):
        assert error(login_with(client, "fake-token")) == "captcha_failed"
    assert login_with(client, "fake-token").status_code == 429
    assert len(fake.sent) == 2


def test_the_login_check_uses_the_login_action(account, cloudflare, make_client) -> None:
    fake = cloudflare({**PASSED, "action": "login"})
    client = make_client()
    fail_twice(client)
    assert login_with(client, "token-from-widget").status_code == 200
    assert len(fake.sent) == 1


def test_production_with_closed_signup_and_no_secret_skips_the_login_check(
    account, configure, make_client
) -> None:
    """Startup allows no secret only while signup is closed: login must not lock people out."""
    client = make_client()
    fail_twice(client)
    configure(environment="production", turnstile_secret_key="", max_accounts=0)
    assert login_with(client, None).status_code == 200
