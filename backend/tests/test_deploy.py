"""The beta deployment (docs/DEPLOY.md): the visitor's address from our own proxy, the startup
warning, migrations that take turns, and the worker's wait for the schema."""

import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from starlette.datastructures import Headers

from app.core.client_ip import CLIENT_IP_HEADER, PROXY_SECRET_HEADER, from_trusted_proxy
from app.main import create_app
from scripts import wait_for_schema
from tests.auth_helpers import login, register
from tests.conftest import BACKEND_DIR, migrate

SECRET = "p" * 40
# migrations/env.py runs migrations when imported, so its key is repeated here (checked below).
MIGRATION_LOCK_KEY = 0x4167656E746C7902


def test_the_lock_key_is_the_one_env_py_takes() -> None:
    env_py = (Path(__file__).resolve().parents[1] / "migrations" / "env.py").read_text()
    assert "MIGRATION_LOCK_KEY = 0x4167656E746C7902" in env_py


def headers(*pairs: tuple[str, str]) -> Headers:
    return Headers(raw=[(name.encode(), value.encode()) for name, value in pairs])


@pytest.mark.parametrize(
    ("pairs", "secret", "expected"),
    [
        (
            ((PROXY_SECRET_HEADER, SECRET), (CLIENT_IP_HEADER, "198.51.100.7")),
            SECRET,
            "198.51.100.7",
        ),
        (
            ((PROXY_SECRET_HEADER, SECRET), (CLIENT_IP_HEADER, " 2001:db8::1 ")),
            SECRET,
            "2001:db8::1",
        ),
        # Wrong, missing or unconfigured secret.
        (((PROXY_SECRET_HEADER, "guess"), (CLIENT_IP_HEADER, "198.51.100.7")), SECRET, None),
        (((CLIENT_IP_HEADER, "198.51.100.7"),), SECRET, None),
        (((PROXY_SECRET_HEADER, SECRET), (CLIENT_IP_HEADER, "198.51.100.7")), None, None),
        (((PROXY_SECRET_HEADER, ""), (CLIENT_IP_HEADER, "198.51.100.7")), "", None),
        # Not exactly one valid address.
        (((PROXY_SECRET_HEADER, SECRET), (CLIENT_IP_HEADER, "not an address")), SECRET, None),
        (
            ((PROXY_SECRET_HEADER, SECRET), (CLIENT_IP_HEADER, "198.51.100.7, 10.0.0.1")),
            SECRET,
            None,
        ),
        (
            (
                (PROXY_SECRET_HEADER, SECRET),
                (CLIENT_IP_HEADER, "198.51.100.7"),
                (CLIENT_IP_HEADER, "203.0.113.9"),
            ),
            SECRET,
            None,
        ),
        (
            (
                (PROXY_SECRET_HEADER, "guess"),
                (PROXY_SECRET_HEADER, SECRET),
                (CLIENT_IP_HEADER, "198.51.100.7"),
            ),
            SECRET,
            None,
        ),
    ],
)
def test_only_our_proxy_names_the_visitor(pairs, secret, expected) -> None:
    assert from_trusted_proxy(headers(*pairs), secret) == expected


@pytest.mark.db
@pytest.mark.parametrize(
    ("sent", "logged"), [(SECRET, "198.51.100.7"), ("p" * 39 + "q", "203.0.113.1")]
)
def test_the_throttles_and_logs_use_the_proxys_address(
    configure, make_client, caplog, sent, logged
):
    configure(proxy_shared_secret=SECRET)
    client = make_client("203.0.113.1")
    proxied = {PROXY_SECRET_HEADER: sent, CLIENT_IP_HEADER: "198.51.100.7"}
    register(client)
    with caplog.at_level(logging.INFO, logger="app.auth.events"):
        login(client, password="a wrong password", headers=proxied)
    assert f"ip={logged} " in caplog.text


def production(env, **values) -> None:
    env(
        ENVIRONMENT="production",
        SESSION_COOKIE_SECURE="true",
        MODEL_PROVIDER="",
        TOOL_FINGERPRINT_KEY="k" * 32,
        TURNSTILE_SECRET_KEY="0x4AAAAAAA" + "t" * 25,
        **values,
    )


@pytest.fixture
def env(monkeypatch):
    from app.core.config import get_settings

    def apply(**values: str) -> None:
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()

    yield apply
    get_settings.cache_clear()


def test_a_short_proxy_secret_is_refused_in_production(env) -> None:
    production(env, TRUSTED_PROXY_HOPS="0", PROXY_SHARED_SECRET="short")
    with pytest.raises(RuntimeError, match="PROXY_SHARED_SECRET") as caught:
        create_app()
    assert "short" not in str(caught.value)


def test_production_warns_when_every_visitor_would_share_one_address(env, caplog) -> None:
    production(env, TRUSTED_PROXY_HOPS="0", PROXY_SHARED_SECRET="")
    with caplog.at_level(logging.WARNING):
        create_app()
    assert "client addresses come from the socket only" in caplog.text


def test_no_warning_with_the_proxy_secret(env, caplog) -> None:
    production(env, TRUSTED_PROXY_HOPS="0", PROXY_SHARED_SECRET=SECRET)
    with caplog.at_level(logging.WARNING):
        create_app()
    assert "client addresses come from the socket only" not in caplog.text
    assert SECRET not in caplog.text


@pytest.mark.db
def test_two_migrations_take_turns(scratch_url) -> None:
    """A second copy waits on the migration lock instead of migrating at the same time."""
    engine = create_engine(scratch_url)
    finished = threading.Event()
    try:
        with engine.connect() as holder:
            holder.execute(text("SELECT pg_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
            thread = threading.Thread(target=lambda: (migrate(engine), finished.set()))
            thread.start()
            deadline = time.monotonic() + 20
            waiting = 0
            while waiting == 0 and time.monotonic() < deadline:
                with engine.connect() as observer:
                    waiting = observer.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity"
                            " WHERE datname = current_database() AND wait_event = 'advisory'"
                        )
                    )
                time.sleep(0.05)
            assert waiting == 1, "the migration did not wait for the lock"
            assert not finished.is_set()
            holder.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": MIGRATION_LOCK_KEY})
            holder.commit()
        thread.join(timeout=60)
        assert finished.is_set()
    finally:
        engine.dispose()


def test_the_worker_starts_once_the_schema_is_current(monkeypatch) -> None:
    monkeypatch.setattr(wait_for_schema, "newest", lambda: {"0020"})
    answers = iter([OperationalError("x", {}, Exception()), {"0019"}, {"0020"}])

    def current():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(wait_for_schema, "current", current)
    assert wait_for_schema.wait(limit_seconds=5, pause_seconds=0) is True


def test_the_worker_gives_up_when_the_schema_stays_old(monkeypatch) -> None:
    monkeypatch.setattr(wait_for_schema, "newest", lambda: {"0020"})
    monkeypatch.setattr(wait_for_schema, "current", lambda: {"0019"})
    monkeypatch.setenv("SCHEMA_WAIT_SECONDS", "0")
    assert wait_for_schema.main() == 1


@pytest.mark.db
def test_the_command_line_migrates_and_releases_its_lock(scratch_url) -> None:
    """`alembic upgrade head`, as start.sh runs it: commits the schema and lets go of the lock."""
    env = {**os.environ, "DATABASE_URL": scratch_url.render_as_string(hide_password=False)}
    for _ in range(2):  # the second run finds nothing to do, and is not stuck on the lock
        done = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert done.returncode == 0, done.stderr[-300:]
    engine = create_engine(scratch_url)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT version_num FROM alembic_version"))
            assert connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
            )
    finally:
        engine.dispose()


def test_a_wrong_proxy_secret_is_reported_at_most_once_a_minute(monkeypatch, caplog) -> None:
    from app.core import client_ip

    monkeypatch.setattr(client_ip, "_last_mismatch_warning", [0.0])
    wrong = headers((PROXY_SECRET_HEADER, "guess"), (CLIENT_IP_HEADER, "198.51.100.7"))
    with caplog.at_level(logging.WARNING, logger="app.core.client_ip"):
        for _ in range(3):
            assert from_trusted_proxy(wrong, SECRET) is None
    assert caplog.text.count("without the right proxy secret") == 1
    assert "guess" not in caplog.text and SECRET not in caplog.text
