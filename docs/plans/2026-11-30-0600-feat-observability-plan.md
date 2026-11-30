---
title: Reliability and observability - Plan
type: feat
date: 2026-11-30
topic: observability
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Reliability and observability - Plan

## Goal Capsule

- **Objective:** An operator can follow one request through the logs, see whether the web process, the database and the worker are healthy, read basic metrics, stop the worker without losing a job, and handle common failures from a runbook.
- **Means:** A JSON log formatter with the request id on every line, a worker heartbeat table reported by `/api/health/ready`, in-process metrics at an internal token-protected endpoint, a worker loop that stops between jobs, and `docs/RUNBOOK.md`.
- **Product authority:** The owner's autonomous-run brief of 2026-11-30 (Step 3), `AGENT_BUILD_GUIDE.md` Slice 6.3.
- **Stop conditions:** 3 failed fix attempts on one failure.
- **Execution profile:** Branch `slice-6.3`, one independent reviewer, break-one-guard, docs, merged to `main` and pushed. No UI, so no browser check.

## Product Contract

### Requirements

- R1. Every log line is one JSON object: time, level, logger, message and `request_id` (`-` outside a request). An exception is logged by its class name only, never its message or traceback (they may hold private text). `LOG_FORMAT=text` keeps the old plain format for local reading. The existing log-privacy tests keep passing.
- R2. The request id is the one `RequestIdMiddleware` already sets and returns in `X-Request-ID`. It reaches the threads that answer a message.
- R3. The worker writes a heartbeat row (`worker_heartbeats`) when it starts and at least every 15 seconds, and deletes it when it stops cleanly. `/api/health/ready` reports `worker: ok | stale | none | unknown` (ok: a beat within 60 seconds). Readiness still depends on the database only: the web can serve while uploads wait for a worker.
- R4. Metrics at `GET /api/internal/metrics`, only with `Authorization: Bearer <METRICS_TOKEN>`. Without a configured token the route answers 404 to everyone. Request counts by method, route template and status class; error counts (5xx); model call latency by purpose (count, total, max, failures); job queue depth by status; the worker heartbeat. No ids, no text, no people.
- R5. The worker stops between jobs on SIGINT or SIGTERM: the running job finishes, the heartbeat row is removed, and it logs that it stopped.
- R6. `docs/RUNBOOK.md`: start and stop, health and metrics, common failures, rotating the Gemini key, backing up and restoring the database.

### Assumptions (taken without the owner)

- "Owner-only or internal" is read as internal: workspace owners are tenants, and server metrics span every workspace. A shared secret token is the simplest internal guard until a deployment adds a private network.
- Metrics are per process and reset on restart; a deployment can scrape them. No metrics library is added.
- Error monitoring (a hosted service) is out of scope: no account exists. The JSON logs are ready for one.
