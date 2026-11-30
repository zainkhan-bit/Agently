"""Cloudflare Turnstile: the human check on signup, and on login after repeated failures.

The browser solves a challenge and sends its token; only this server-side check makes it count.
Cloudflare's documented test secrets are answered here, without the network, as Cloudflare would
answer them: development and tests use them, and production refuses to start with one.
"""

import logging
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.core.errors import AppError, DependencyUnavailableError

logger = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
# Public test values: https://developers.cloudflare.com/turnstile/troubleshooting/testing/
# ruff: noqa: S105
TEST_SECRET_PASSES = "1x0000000000000000000000000000000AA"
TEST_SECRET_FAILS = "2x0000000000000000000000000000000AA"
TEST_SECRET_TOKEN_SPENT = "3x0000000000000000000000000000000AA"
TEST_SECRETS = frozenset({TEST_SECRET_PASSES, TEST_SECRET_FAILS, TEST_SECRET_TOKEN_SPENT})
# What the widget gives for Cloudflare's test site keys.
TEST_TOKEN = "XXXX.DUMMY.TOKEN.XXXX"
TOKEN_MAX_LENGTH = 2048
TIMEOUT_SECONDS = 5.0


class CaptchaRequiredError(AppError):
    code = "captcha_required"
    message = "Please confirm you are a person, then try again."


class CaptchaFailedError(AppError):
    code = "captcha_failed"
    message = "The human check did not pass. Please complete it again."


class CaptchaUnavailableError(DependencyUnavailableError):
    code = "captcha_unavailable"
    message = "The human check is not available right now. Please try again in a minute."


def enabled() -> bool:
    """False only in production with no secret, which startup allows only while signup is
    closed. Login then goes without the check rather than refuse everyone after failures."""
    settings = get_settings()
    return settings.turnstile_secret_key is not None or not settings.is_production


def secret() -> str:
    """The configured secret; outside production, Cloudflare's always-passing test secret."""
    settings = get_settings()
    if settings.turnstile_secret_key is not None:
        return settings.turnstile_secret_key.get_secret_value()
    if settings.is_production:
        # check_production_safety refuses this at startup while signup is open.
        raise CaptchaUnavailableError()
    return TEST_SECRET_PASSES


def verify(token: str | None, ip: str, action: str) -> None:
    """Raise unless Cloudflare accepts ``token`` for this action, solved on one of our own pages.
    Fails closed when Cloudflare cannot answer.

    The token is never logged. The client's address goes to Cloudflare, as its docs advise.
    """
    if not token:
        raise CaptchaRequiredError()
    if len(token) > TOKEN_MAX_LENGTH:
        raise CaptchaFailedError()
    key = secret()
    if key in TEST_SECRETS:
        if key != TEST_SECRET_PASSES:
            raise CaptchaFailedError()
        return
    data = {"secret": key, "response": token}
    if ip != "unknown":
        data["remoteip"] = ip
    try:
        response = httpx.post(SITEVERIFY_URL, data=data, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
        outcome = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("turnstile check unavailable (%s)", type(exc).__name__)
        raise CaptchaUnavailableError() from exc
    if not isinstance(outcome, dict) or outcome.get("success") is not True:
        codes = outcome.get("error-codes") if isinstance(outcome, dict) else None
        if isinstance(codes, list) and any(
            code in ("missing-input-secret", "invalid-input-secret") for code in codes
        ):
            # Our configuration, not the person: they cannot fix it by trying again.
            logger.error("turnstile secret refused by Cloudflare")
            raise CaptchaUnavailableError()
        raise CaptchaFailedError()
    # Cloudflare's own advice: a token solved for another action, or on another site, is refused.
    hosts = {urlsplit(origin).hostname for origin in get_settings().allowed_origins}
    if outcome.get("action") != action or outcome.get("hostname") not in hosts:
        raise CaptchaFailedError()
