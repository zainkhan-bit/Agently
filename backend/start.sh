#!/bin/sh
# Entry point of the Railway image (Dockerfile). PROCESS chooses the service:
#   web     migrate the database, then serve the API on $PORT
#   worker  wait until the database schema is current, then process documents
# Only the API runs migrations; the advisory lock in migrations/env.py makes any second copy wait
# rather than migrate at the same time.
set -eu

case "${PROCESS:-web}" in
  web)
    alembic upgrade head
    # --no-proxy-headers: the client address comes from backend/app/core/client_ip.py only.
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --no-proxy-headers \
      --timeout-graceful-shutdown 20
    ;;
  worker)
    python -m scripts.wait_for_schema
    exec python -m app.worker
    ;;
  *)
    echo "PROCESS must be web or worker" >&2
    exit 64
    ;;
esac
