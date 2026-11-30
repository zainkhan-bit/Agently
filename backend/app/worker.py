"""The background worker (ADR-0004): one job at a time, outside every web request.

    backend> .venv\\Scripts\\python -m app.worker

Stop it with Ctrl+C or SIGTERM: the running job finishes first. Several workers may run: each job
is claimed by one of them. Each keeps a heartbeat row fresh, which /api/health/ready reports.
"""

import logging
import signal
import sys
import threading
import time

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.logs import configure_logging
from app.models import Base  # noqa: F401 - registers every table
from app.modules.jobs import service as jobs
from app.modules.jobs.models import PROCESS_SOURCE, Job
from app.modules.knowledge import processing, storage
from app.modules.operations import service as operations

logger = logging.getLogger(__name__)

IDLE_SECONDS = 2.0
SWEEP_EVERY_SECONDS = 600.0
HANDLERS = {PROCESS_SOURCE: processing.process_source}
# After a crash: records the failure, retrying while attempts remain. Commit.
FAILURE_HANDLERS = {PROCESS_SOURCE: processing.record_failure}


def run_once(db: Session | None = None) -> bool:
    """Handle the next due job, if any. Returns whether there was one."""
    if db is None:
        with get_session_factory()() as session:
            return run_once(session)
    job = jobs.claim(db, processing.LEASE, _give_up)
    if job is None:
        return False
    try:
        HANDLERS[job.kind](db, job)
    except Exception as error:  # noqa: BLE001 - its message may hold private text
        db.rollback()
        logger.error("job failed (%s, %s)", job.id, type(error).__name__)
        job = db.get(Job, job.id, populate_existing=True)
        if job is not None:
            FAILURE_HANDLERS[job.kind](db, job, "processing_failed")
    return True


def _give_up(db: Session, job: Job) -> None:
    if job.kind == PROCESS_SOURCE:
        processing.give_up(db, job)


def sweep() -> None:
    with get_session_factory()() as db:
        removed = storage.sweep(db)
    if removed:
        logger.info("removed %d knowledge file(s) without a record", removed)


def beat(worker_id: str) -> None:
    with get_session_factory()() as db:
        operations.beat(db, worker_id)


def _beat_safely(worker_id: str) -> None:
    """A failed beat never stops the jobs: readiness then says stale, which is the truth."""
    try:
        beat(worker_id)
    except Exception as error:  # noqa: BLE001
        logger.warning("worker heartbeat not written (%s)", type(error).__name__)


def goodbye(worker_id: str) -> None:
    try:
        with get_session_factory()() as db:
            operations.goodbye(db, worker_id)
    except Exception as error:  # noqa: BLE001 - the row ages out; readiness then says stale
        logger.warning("worker heartbeat not removed (%s)", type(error).__name__)


def serve(stopping: threading.Event, worker_id: str | None = None) -> None:
    """Work until asked to stop. A stop is seen between jobs: the running job always finishes,
    then the heartbeat row goes."""
    worker_id = worker_id or operations.new_worker_id()
    logger.info("worker started")
    swept = beaten = float("-inf")  # at once: the monotonic clock may start near zero
    try:
        while not stopping.is_set():
            try:
                if time.monotonic() - beaten > operations.BEAT_EVERY_SECONDS:
                    beaten = time.monotonic()
                    _beat_safely(worker_id)
                if time.monotonic() - swept > SWEEP_EVERY_SECONDS:
                    swept = time.monotonic()
                    sweep()
                busy = run_once()
            except Exception as error:  # noqa: BLE001 - keep working; the database may come back
                logger.error("worker step failed (%s)", type(error).__name__)
                busy = False
            if not busy:
                stopping.wait(IDLE_SECONDS)  # a stop ends it early (on Windows, within it)
    finally:
        goodbye(worker_id)
        logger.info("worker stopped")


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    stopping = threading.Event()

    def stop(*_) -> None:
        if not stopping.is_set():
            logger.info("worker stopping after the current job")
        stopping.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    serve(stopping)
    return 0


if __name__ == "__main__":
    sys.exit(main())
