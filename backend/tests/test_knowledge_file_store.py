"""KNOWLEDGE_FILE_STORE=database: uploads live in PostgreSQL, so a worker on another machine can
read them (Railway services cannot share a disk), and they go with their source."""

# The imported fixtures are used as arguments.
# ruff: noqa: F401, F811

import pytest
from sqlalchemy import func, inspect, select

from app.models import KnowledgeChunk, KnowledgeFile, KnowledgeSource
from app.modules.jobs import service as jobs
from app.modules.knowledge import processing, storage
from tests.auth_helpers import PASSWORD
from tests.test_agents_api import s
from tests.test_conversations import c
from tests.test_knowledge import TEXT, files, upload
from tests.test_processing import chunks, run, source

pytestmark = pytest.mark.db


@pytest.fixture
def in_database(configure):
    configure(knowledge_file_store="database")


def stored(db_session) -> list[KnowledgeFile]:
    db_session.expire_all()
    return list(db_session.scalars(select(KnowledgeFile)))


def test_an_upload_is_kept_in_the_database_not_on_disk(in_database, c, db_session) -> None:
    assert upload(c, TEXT).status_code == 201
    kept = stored(db_session)
    assert [(row.storage_name, row.content) for row in kept] == [
        (source(db_session).storage_name, TEXT)
    ]
    assert files() == []  # nothing on the API's disk, not even in the incoming folder


def test_the_worker_processes_a_file_from_the_database(in_database, c, db_session) -> None:
    upload(c, TEXT)
    assert run(db_session) is True
    assert source(db_session).status == "ready"
    assert chunks(db_session)
    assert files() == []  # the worker's private copy is gone


def test_a_file_missing_from_the_database_fails_without_retry(in_database, c, db_session) -> None:
    upload(c, TEXT)
    db_session.delete(stored(db_session)[0])
    db_session.commit()
    run(db_session)
    found = source(db_session)
    assert (found.status, found.error_code) == ("failed", "file_missing")


def test_deleting_the_source_deletes_its_file(in_database, c, db_session) -> None:
    upload(c, TEXT)
    source_id = source(db_session).id
    assert c.owner.delete(f"{c.agent_url}/sources/{source_id}").status_code == 204
    assert stored(db_session) == []


def test_deleting_the_agent_deletes_its_files(in_database, c, db_session) -> None:
    upload(c, TEXT)
    assert c.owner.delete(c.agent_url).status_code == 204
    assert stored(db_session) == []
    assert db_session.scalar(select(func.count()).select_from(KnowledgeSource)) == 0


def test_deleting_the_workspace_deletes_its_files(in_database, c, db_session) -> None:
    upload(c, TEXT)
    assert c.owner.delete(f"/api/workspaces/{c.workspace}").status_code == 204
    assert stored(db_session) == []


def test_deleting_the_account_deletes_files_of_workspaces_it_alone_had(
    in_database, c, db_session
) -> None:
    upload(c, TEXT, client=c.owner)
    c.owner.delete(f"/api/workspaces/{c.workspace}/members/{c.member_id}")  # owner now alone
    deleted = c.owner.post(
        "/api/auth/delete-account",
        json={"password": PASSWORD, "confirm": "delete my account"},
    )
    assert deleted.status_code == 204
    assert stored(db_session) == []


def test_reading_the_file_keeps_the_workers_claim(in_database, c, db_session) -> None:
    """The lease the worker claimed must not be reloaded: it is how a worker whose lease ran out
    learns another one took the job over (jobs.lock_if_mine)."""
    upload(c, TEXT)
    name = source(db_session).storage_name  # (this helper expires everything: before the claim)
    job = jobs.claim(db_session, processing.LEASE)
    with storage.readable(db_session, name) as path:
        assert path is not None and path.read_bytes() == TEXT
    assert not inspect(job).expired_attributes


def test_a_file_kept_on_disk_before_the_switch_is_still_read(c, db_session, configure) -> None:
    upload(c, TEXT)  # disk store
    configure(knowledge_file_store="database")
    assert run(db_session) is True
    assert source(db_session).status == "ready"


def test_a_file_kept_in_the_database_before_the_switch_is_still_read(
    in_database, c, db_session, configure
) -> None:
    upload(c, TEXT)
    configure(knowledge_file_store="disk")
    assert run(db_session) is True
    assert source(db_session).status == "ready"


def test_a_failed_upload_leaves_no_file(in_database, c, db_session) -> None:
    response = upload(c, b"\x00\x01 not text", name="notes.txt")
    assert response.status_code == 422
    assert stored(db_session) == []
    assert files() == []


def test_the_disk_store_is_unchanged(c, db_session) -> None:
    upload(c, TEXT)
    assert stored(db_session) == []
    assert storage.path_of(source(db_session).storage_name).read_bytes() == TEXT
    assert run(db_session) is True
    assert source(db_session).status == "ready"
