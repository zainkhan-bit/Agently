"""MAX_ACCOUNTS: the beta's size. Signups beyond it are refused kindly, and races cannot pass it."""

import pytest
from sqlalchemy import func, select

from app.models import User
from app.modules.identity.service import SIGNUP_LOCK_KEY
from tests.auth_helpers import login, me, register
from tests.test_workspace_concurrency import factory, race  # noqa: F401  (fixture)

pytestmark = pytest.mark.db


def test_signup_beyond_the_cap_is_refused_kindly(configure, api, make_client) -> None:
    configure(max_accounts=2)
    assert register(api, email="one@example.com").status_code == 201
    assert register(make_client(), email="two@example.com").status_code == 201

    late = make_client()
    response = register(late, email="three@example.com")

    assert response.status_code == 403
    body = response.json()["error"]
    assert body["code"] == "signup_full"
    assert "beta is full" in body["message"]
    assert late.cookies.get("agently_session") is None
    assert me(late).status_code == 401
    # Existing accounts still sign in.
    assert login(make_client(), email="one@example.com").status_code == 200


def test_full_beta_does_not_say_whether_an_email_exists(configure, api, make_client) -> None:
    configure(max_accounts=1)
    register(api, email="one@example.com")

    taken = register(make_client(), email="one@example.com")
    new = register(make_client(), email="new@example.com")

    assert taken.status_code == new.status_code == 403
    assert taken.json()["error"]["code"] == new.json()["error"]["code"] == "signup_full"


def test_zero_closes_signup(configure, api) -> None:
    configure(max_accounts=0)
    assert register(api).json()["error"]["code"] == "signup_full"


def test_a_deleted_account_frees_its_place(configure, api, make_client) -> None:
    configure(max_accounts=1)
    register(api, email="one@example.com")
    deleted = api.post(
        "/api/auth/delete-account",
        json={"password": "correct horse battery", "confirm": "delete my account"},
    )
    assert deleted.status_code == 204

    assert register(make_client(), email="two@example.com").status_code == 201


def test_parallel_signups_cannot_pass_the_cap(configure, factory, make_client) -> None:  # noqa: F811
    """Both wait on the signup lock with one place left; exactly one gets it."""
    with factory() as session:
        existing = session.scalar(select(func.count()).select_from(User))
    configure(max_accounts=existing + 1)
    clients = [make_client(), make_client("203.0.113.2")]

    responses = race(
        factory,
        select(func.pg_advisory_xact_lock(SIGNUP_LOCK_KEY)),
        [
            lambda: register(clients[0], email="first@example.com"),
            lambda: register(clients[1], email="second@example.com"),
        ],
    )

    assert sorted(response.status_code for response in responses) == [201, 403]
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == existing + 1
