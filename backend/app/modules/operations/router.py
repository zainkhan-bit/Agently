"""Internal metrics, under /api/internal/metrics.

Not for people: for whoever runs the server. It answers only with the METRICS_TOKEN bearer token,
and when no token is configured it does not exist (404 for everyone). Counts only: no ids, no
text, no people, no workspace names.
"""

import hmac
from typing import Annotated

from fastapi import APIRouter, Header

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.metrics import METRICS
from app.modules.identity.dependencies import Db
from app.modules.operations import service

router = APIRouter(prefix="/internal", tags=["internal"])


def _allowed(authorization: str | None) -> bool:
    token = get_settings().metrics_token
    if token is None or not token.get_secret_value():
        return False
    expected = f"Bearer {token.get_secret_value()}"
    return authorization is not None and hmac.compare_digest(
        authorization.encode(), expected.encode()
    )


@router.get("/metrics")
def metrics(db: Db, authorization: Annotated[str | None, Header()] = None) -> dict:
    """Without the token, exactly as if the route did not exist."""
    if not _allowed(authorization):
        raise NotFoundError()
    return {
        **METRICS.snapshot(),
        "jobs": service.queue_depth(db),
        "worker": service.worker_status(db),
    }
