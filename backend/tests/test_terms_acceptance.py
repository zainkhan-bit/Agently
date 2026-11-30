"""Signup needs the checkbox (18+, outside the EEA/UK/Switzerland, Terms and Privacy), and the
acceptance is recorded with the documents' version."""

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.models import User
from app.modules.identity.captcha import TEST_TOKEN
from app.modules.identity.service import TERMS_VERSION
from tests.auth_helpers import PASSWORD, register

pytestmark = pytest.mark.db


@pytest.mark.parametrize("accepted", [None, False, "yes", 1])
def test_signup_without_acceptance_is_refused(api, db_session, accepted) -> None:
    body = {"email": "a@example.com", "password": PASSWORD, "captcha_token": TEST_TOKEN}
    if accepted is not None:
        body["accept_terms"] = accepted
    response = api.post("/api/auth/register", json=body)

    assert response.status_code == 422
    assert db_session.scalar(select(func.count()).select_from(User)) == 0
    if accepted in (None, False):
        error = response.json()["error"]
        assert error["details"][0]["loc"][-1] == "accept_terms"
        assert "Terms and Privacy Policy" in error["details"][0]["msg"]


def test_acceptance_is_recorded_with_its_version(api, db_session, advance) -> None:
    advance()
    response = register(api)
    assert response.status_code == 201

    user = db_session.scalar(select(User).where(User.email == "a@example.com"))
    assert user.terms_version == TERMS_VERSION
    assert user.terms_accepted_at == clock.now()
    assert set(response.json()) == {"id", "email", "created_at"}  # not in the public user


def test_the_backend_version_matches_the_published_documents() -> None:
    from pathlib import Path

    legal = Path(__file__).resolve().parents[2] / "frontend" / "src" / "config" / "legal.ts"
    assert f'version: "{TERMS_VERSION}"' in legal.read_text(encoding="utf-8")
