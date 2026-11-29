---
title: Automated CI - Plan
type: feat
date: 2026-11-29
topic: automated-ci
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Automated CI - Plan

## Goal Capsule

- **Objective:** Every push and pull request to `main` runs the same checks the owner runs locally, against a real PostgreSQL, and fails when anything fails, including when database tests did not run.
- **Means:** One GitHub Actions workflow with a backend job (PostgreSQL service container, ruff lint and format, every backend test through `scripts/run_tests.py`, isolation parts included) and a frontend job (lint, typecheck, tests, build).
- **Product authority:** The owner's autonomous-run brief of 2026-11-29 (Step 5), `AGENT_BUILD_GUIDE.md` Phase 6 (CI), `docs/ROADMAP.md` Phase 6.
- **Stop conditions:** Stop after 3 failed attempts to fix a CI-environment failure; never weaken or skip a test to get green.
- **Execution profile:** Branch `slice-6.4`, merged to `main` and pushed; the first run is checked with `gh`.
- **Open blockers:** None.

## Product Contract

### Requirements

- R1. The workflow runs on push and pull request to `main`, with read-only repository permissions and no secrets.
- R2. Backend: a PostgreSQL service container (16 or newer: `message_sources` needs 15+); `ruff check .` and `ruff format --check .`; every backend test file through `scripts/run_tests.py`, so the batches and the six isolation parts run as they do locally.
- R3. The backend job fails if any database test is skipped (`REQUIRE_DATABASE_TESTS=1`).
- R4. Frontend: `npm ci`, then lint, typecheck, tests and build.
- R5. `MODEL_PROVIDER=mock`. Real-provider checks never run in CI (they are scripts, not tests, and the tests force no provider).

### Assumptions (taken without the owner)

- PostgreSQL 17 in CI (the local server is 18.6; 17 is the newest image line known to be widely available on GitHub's runners). The database password in the workflow is a throwaway for the service container, not a secret.
- Python 3.14 and Node 24, as on the development machine.
- `REQUIRE_DATABASE_TESTS=1` fails the run when any test is skipped; no test skips on purpose today.
