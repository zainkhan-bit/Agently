"""Liveness and readiness endpoints."""

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core import database
from app.core.config import get_settings
from app.modules.operations import service as operations

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def liveness() -> dict[str, str]:
    """The process is up. Does not touch dependencies.

    Outside production it also names the model provider, so that the browser checks can refuse
    to run against a real one (docs/manual-checks/require-mock.js). Production says nothing more.
    """
    settings = get_settings()
    if settings.is_production:
        return {"status": "ok"}
    return {"status": "ok", "provider": settings.model_provider or "none"}


@router.get("/ready")
def readiness() -> JSONResponse:
    """Dependencies are reachable. 503 when any required dependency is not ready."""
    db_status = database.check_database()
    ready = db_status == "ok"
    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            # The worker is reported, not required: the web serves while uploads wait for one.
            "checks": {"database": db_status, "worker": _worker() if ready else "unknown"},
        },
    )


def _worker() -> str:
    """ok, stale or none; unknown when it cannot be read. Never raises."""
    try:
        with database.get_session_factory()() as db:
            return operations.worker_status(db)
    except Exception as exc:  # noqa: BLE001 - readiness must report, not crash
        logger.warning("worker heartbeat not read: %s", type(exc).__name__)
        return "unknown"
