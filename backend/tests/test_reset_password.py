"""The operator's manual password reset (docs/RUNBOOK.md): a new one-time password, every session
signed out, the account's failed sign-ins forgotten, the password shown once and never logged."""

import logging

import pytest

from scripts import reset_password
from tests.auth_helpers import PASSWORD, login, me, register

pytestmark = pytest.mark.db


def test_the_new_password_works_and_the_old_one_and_sessions_do_not(
    configure, api, make_client, db_session
) -> None:
    register(api)
    other_device = make_client("198.51.100.2")
    assert login(other_device).status_code == 200
    new = reset_password.new_password()

    assert reset_password.reset(db_session, "A@Example.com", new) is True

    assert me(api).status_code == 401 and me(other_device).status_code == 401
    assert login(make_client(), password=PASSWORD).status_code == 401
    assert login(make_client(), password=new).status_code == 200


def test_the_accounts_failed_sign_ins_are_forgotten(configure, api, make_client, db_session):
    configure(login_captcha_after_failures=2)
    register(api)
    for _ in range(3):
        login(make_client("198.51.100.3"), password="a wrong password")
    new = reset_password.new_password()
    reset_password.reset(db_session, "a@example.com", new)
    # From another network, no human check: the account's own failures are gone.
    assert login(make_client("198.51.100.4"), password=new).status_code == 200


def test_an_unknown_email_changes_nothing(db_session) -> None:
    assert reset_password.reset(db_session, "nobody@example.com", "x" * 24) is False


def test_passwords_are_long_random_and_easy_to_type() -> None:
    made = {reset_password.new_password() for _ in range(50)}
    assert len(made) == 50
    assert all(len(p) == 24 and not set(p) & set("0O1lI") and p.isalnum() for p in made)


def test_nothing_changes_without_confirm(monkeypatch, capsys) -> None:
    def no_database():
        raise AssertionError("must not connect")

    monkeypatch.setattr(reset_password, "get_session_factory", no_database)
    assert reset_password.main(["a@example.com"]) == 2
    assert "Nothing changed" in capsys.readouterr().err


def test_main_prints_the_password_once_and_logs_nothing(
    configure, api, db_session, monkeypatch, capsys, caplog
) -> None:
    register(api)
    monkeypatch.setattr(reset_password, "get_session_factory", lambda: lambda: db_session)
    monkeypatch.setattr(reset_password, "new_password", lambda: "Kx" * 12)
    with caplog.at_level(logging.DEBUG):
        assert reset_password.main(["a@example.com", "--confirm"]) == 0
    out = capsys.readouterr().out
    assert out.count("Kx" * 12) == 1
    assert "Kx" * 12 not in caplog.text
