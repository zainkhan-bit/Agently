"""Worker heartbeats and job queue depth, for readiness and metrics."""

import logging
import os
import socket
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core import clock
from app.modules.jobs.models import Job
from app.modules.operations.models import WorkerHeartbeat

logger = logging.getLogger(__name__)

BEAT_EVERY_SECONDS = 15.0
FRESH = timedelta(seconds=60)  # a beat older than this: the worker is stale
FORGOTTEN = timedelta(days=1)  # rows of workers that died without saying goodbye


def new_worker_id() -> str:
    return f"{socket.gethostname()[:100]}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def beat(db: Session, worker_id: str) -> None:
    """Record that this worker is alive, and forget workers that died long ago. Commits."""
    now = clock.now()
    db.execute(
        insert(WorkerHeartbeat)
        .values(worker_id=worker_id, started_at=now, beat_at=now)
        .on_conflict_do_update(index_elements=["worker_id"], set_={"beat_at": now})
    )
    db.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.beat_at < now - FORGOTTEN))
    db.commit()


def goodbye(db: Session, worker_id: str) -> None:
    """A clean stop: this worker is gone. Commits."""
    db.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id))
    db.commit()


def worker_status(db: Session) -> str:
    """ok: some worker beat within a minute; stale: the newest beat is older; none: no row."""
    newest = db.scalar(select(func.max(WorkerHeartbeat.beat_at)))
    if newest is None:
        return "none"
    return "ok" if clock.now() - newest <= FRESH else "stale"


def queue_depth(db: Session) -> dict[str, int]:
    """Jobs by status: how much background work is waiting, running or done."""
    return {
        status: count
        for status, count in db.execute(select(Job.status, func.count()).group_by(Job.status))
    }
