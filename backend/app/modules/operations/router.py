"""Internal metrics, under /api/internal/metrics.

Not for people: for whoever runs the server. It answers only with the METRICS_TOKEN bearer token.
Without it, the answer is the same 404 as for a path that does not exist, given before any database
work, and the route is not in the API schema. (Another method still gets 405.) Counts only: no
ids, no text, no people, no workspace names.
"""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from starlette.exceptions import HTTPException

from app.core.config import get_settings
from app.core.metrics import METRICS
from app.modules.identity.dependencies import Db
from app.modules.operations import service

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
    token = get_settings().metrics_token
    secret = token.get_secret_value() if token is not None else ""
    allowed = bool(secret) and hmac.compare_digest(
        (authorization or "").encode(), f"Bearer {secret}".encode()
    )
    if not allowed:
        raise HTTPException(status_code=404, detail="Not Found")


# Before the session: a refused caller costs no database work.
@router.get("/metrics", dependencies=[Depends(require_token)])
def metrics(db: Db) -> dict:
    return {
        **METRICS.snapshot(),
        "jobs": service.queue_depth(db),
        "worker": service.worker_status(db),
    }
