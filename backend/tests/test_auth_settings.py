"""Auth settings: safe defaults, and production refuses insecure configuration."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.main import create_app
from scripts import delete_check_accounts, seed_dev

# Shaped like a real secret; not a Cloudflare test key.
TURNSTILE = "0x4AAAAAAA" + "b" * 25


def settings(**values) -> Settings:
    return Settings(_env_file=None, **values)


@pytest.fixture
def env(monkeypatch):
    def apply(**values: str) -> None:
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    yield apply
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("environment", "secure"), [("development", False), ("test", True), ("production", True)]
)
def test_cookie_secure_defaults_by_environment(environment: str, secure: bool) -> None:
    assert settings(environment=environment).session_cookie_is_secure is secure


def test_cookie_secure_can_be_enabled_in_development() -> None:
    assert settings(environment="development", session_cookie_secure=True).session_cookie_is_secure


def test_default_allowlist_is_the_local_frontend() -> None:
    assert settings().allowed_origins == ["http://localhost:3000"]


def test_allowlist_is_read_from_the_environment(env) -> None:
    env(ALLOWED_ORIGINS='["https://app.example.com","http://localhost:3000"]')
    assert get_settings().allowed_origins == ["https://app.example.com", "http://localhost:3000"]


def test_production_refuses_an_insecure_cookie(env) -> None:
    env(ENVIRONMENT="production", TRUSTED_PROXY_HOPS="1", SESSION_COOKIE_SECURE="false")
    with pytest.raises(RuntimeError, match="SESSION_COOKIE_SECURE"):
        create_app()


def test_production_requires_an_explicit_proxy_hop_count(env, monkeypatch) -> None:
    env(ENVIRONMENT="production")
    monkeypatch.delenv("TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_HOPS"):
        create_app()


@pytest.fixture
def unset_environment(env, monkeypatch):
    """No ENVIRONMENT anywhere, as in a deployment that forgot it."""
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    env(TRUSTED_PROXY_HOPS="1", TOOL_FINGERPRINT_KEY="k" * 32, TURNSTILE_SECRET_KEY=TURNSTILE)


def test_unset_environment_means_production(unset_environment) -> None:
    assert get_settings().is_production
    assert get_settings().session_cookie_is_secure
    app = create_app()
    assert app.docs_url is None and app.openapi_url is None


def test_unset_environment_refuses_an_insecure_cookie(unset_environment, env) -> None:
    env(SESSION_COOKIE_SECURE="false")
    with pytest.raises(RuntimeError, match="SESSION_COOKIE_SECURE"):
        create_app()


def test_unset_environment_requires_a_proxy_hop_count(unset_environment, env) -> None:
    env(TRUSTED_PROXY_HOPS="")
    with pytest.raises(RuntimeError, match="TRUSTED_PROXY_HOPS"):
        create_app()


def test_blank_environment_does_not_start(unset_environment, env) -> None:
    env(ENVIRONMENT="")
    with pytest.raises(ValidationError):
        create_app()


@pytest.mark.parametrize("main", [seed_dev.main, lambda: delete_check_accounts.main(["--all"])])
def test_unset_environment_stops_the_development_scripts(unset_environment, env, main) -> None:
    env(DATABASE_URL="postgresql+psycopg://u:p@localhost:1/agently")
    assert main() == 1


def test_env_example_is_for_development() -> None:
    example = Path(__file__).resolve().parents[1] / ".env.example"
    assert "ENVIRONMENT=development" in example.read_text(encoding="utf-8").splitlines()


def test_production_starts_when_configured(env) -> None:
    env(
        ENVIRONMENT="production",
        TRUSTED_PROXY_HOPS="1",
        SESSION_COOKIE_SECURE="true",
        MODEL_PROVIDER="",  # a developer's backend/.env may name the mock
        TOOL_FINGERPRINT_KEY="k" * 32,
        TURNSTILE_SECRET_KEY=TURNSTILE,
    )
    create_app()


@pytest.mark.parametrize("key", ["", "k" * 31])
def test_production_requires_a_tool_fingerprint_key(env, key) -> None:
    env(
        ENVIRONMENT="production",
        TRUSTED_PROXY_HOPS="1",
        SESSION_COOKIE_SECURE="true",
        MODEL_PROVIDER="",
        TOOL_FINGERPRINT_KEY=key,
        TURNSTILE_SECRET_KEY=TURNSTILE,
    )
    with pytest.raises(RuntimeError, match="TOOL_FINGERPRINT_KEY") as caught:
        create_app()
    assert "kkkk" not in str(caught.value)


def test_default_throttle_limits() -> None:
    defaults = settings()
    assert defaults.login_window_minutes == 15
    assert defaults.login_limit_per_account_ip == 5
    assert defaults.login_limit_per_account == 50
    assert defaults.login_limit_per_ip == 20
    assert defaults.signup_window_minutes == 60
    assert defaults.signup_limit_per_ip == 5


@pytest.mark.parametrize("name", ["TRUSTED_PROXY_HOPS", "SESSION_COOKIE_SECURE"])
def test_blank_value_means_not_configured(name: str, monkeypatch) -> None:
    monkeypatch.setenv(name, "")
    assert getattr(settings(), name.lower()) is None


@pytest.fixture
def production(env):
    env(
        ENVIRONMENT="production",
        TRUSTED_PROXY_HOPS="0",
        SESSION_COOKIE_SECURE="true",
        MODEL_PROVIDER="",
        TOOL_FINGERPRINT_KEY="k" * 32,
        TURNSTILE_SECRET_KEY="",
        MAX_ACCOUNTS="25",
    )


def test_production_with_open_signup_requires_a_turnstile_secret(production) -> None:
    with pytest.raises(RuntimeError, match="TURNSTILE_SECRET_KEY must be set"):
        create_app()


def test_production_with_closed_signup_starts_without_turnstile(production, env) -> None:
    env(MAX_ACCOUNTS="0")
    create_app()


@pytest.mark.parametrize("prefix", ["1x", "2x", "3x"])
def test_production_refuses_a_cloudflare_test_secret(production, env, prefix) -> None:
    env(TURNSTILE_SECRET_KEY=prefix + "0000000000000000000000000000000AA")
    with pytest.raises(RuntimeError, match="test key") as caught:
        create_app()
    assert "0000000000" not in str(caught.value)
