---
title: Usage ledger - Plan
type: feat
date: 2026-11-30
topic: usage-ledger
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Usage ledger - Plan

## Goal Capsule

- **Objective:** Every model call the server makes leaves one usage row (tokens in and out, estimated cost, provider, model, status), and workspace owners can see what their workspace used this month, by agent and by member. Members see only their own use.
- **Means:** A `usage_records` table built to ADR-0005 decision 3, written by the builder and by every round of the runtime (first call, tool follow-ups, the continuation after approvals), a summary API, and a Usage page.
- **Product authority:** The owner's autonomous-run brief of 2026-11-30 (Step 1), `AGENT_BUILD_GUIDE.md` Slice 6.1, ADR-0005, ADR-0006.
- **Stop conditions:** 3 failed fix attempts on one failure; anything needing money or a key is BLOCKED and skipped.
- **Execution profile:** Branch `slice-6.1`, one independent reviewer, break-one-guard, browser check, merged to `main` and pushed.

## Product Contract

### Requirements

- R1. One `usage_records` row per model call that was sent (or may have been): builder drafts (`builder`), the first call of an answer (`chat`), each later round after tool results (`tool_followup`), and every call of a continued answer after approvals (`approval_continue`).
- R2. Rows hold no content: no prompts, messages, tool arguments or results, and no conversation id. Only ids, purpose, provider, model, status, token counts, estimated cost and the time.
- R3. Rows survive deletion. `workspace_id`, `user_id`, `agent_id` and `execution_id` are foreign keys with `ON DELETE SET NULL`, and `workspace_ref` and `user_ref` are plain copies that are never cleared (ADR-0005 decision 3).
- R4. Tokens the provider did not report (a failed, stopped or timed-out call) are stored as unknown (NULL), and so is the cost. Nothing is guessed.
- R5. The cost is an estimate from the server's price table (`providers/models.py`), the same formula the spending limit settles with. The mock costs 0.
- R6. Reconciliation with `provider_spend`: a real call that succeeded is linked to its spending row (`spend_id`, unique), and both hold the same cost. The spending limit keeps summing `provider_spend` only and the usage view sums `usage_records` only, so nothing is counted twice. The spending total may be higher: it keeps the worst-case reservation of a failed call that may have been charged, which the ledger shows as unknown.
- R7. A retried request that returns the stored answer makes no call and records nothing. A row is written once per call.
- R8. `GET /api/workspaces/{id}/usage?month=YYYY-MM` (default: the current UTC month). Owners get the workspace totals, by agent and by member. Members get only their own totals and their own by agent, and no by-member list. Deleted agents and former members are grouped and labelled, never named from deleted data.
- R9. A Usage page in the workspace sidebar, readable by every member, saying which view they see.
- R10. The isolation matrix covers the route (a new isolation part, `usage`).
- R11. Limits before expensive work stay as they are: the server-wide spending limit, the per-person and per-workspace draft throttles, and the tool caps. This slice adds no new limit.

### Assumptions (taken without the owner)

- A month is a UTC calendar month.
- Owners see members' usage counts (calls, tokens, cost) by member. This shows activity, never content, and matches the brief.
- A usage row that cannot be written is logged by type and the answer goes on: losing a usage row is better than failing a paid answer. If the agent, execution or workspace was deleted during the call, the row is written again without those links.
- "Status" is the call's own outcome: `succeeded`, `failed`, `cancelled` or `timed_out`. A draft the model wrote but that failed validation is a succeeded call.

## Implementation Units

1. **Table and migration `0016_usage_records`.** Model in `app/modules/usage/models.py`; check constraints for purpose, status, non-negative counts and cost, and "known cost needs known tokens"; indexes on (workspace_id, created_at) and (user_ref, created_at).
2. **Recording.** `app/modules/usage/service.py` `record(db, ...)`, committed on the caller's session (the runtime records between rounds, on its own thread). `Completion.spend_id` is set by `MeteredProvider` so the row can name its spending row.
3. **Builder.** `generate_draft` records its one call.
4. **Runtime.** `Run.pieces` records each round once the call has ended, with the purpose of that round.
5. **Summary API and router** `app/modules/usage/router.py`.
6. **Frontend** `features/usage/UsageView.tsx`, route `/workspaces/[id]/usage`, sidebar link.
7. **Tests:** `test_usage_ledger.py` (recording, tokens unknown, mock cost, metered link and equal cost, retries, deletion survives, purpose of each round, approvals continuation), `test_usage_api.py` (owner vs member views, month filter, deleted agent and former member labels), the isolation part, frontend tests.
8. **Docs:** `docs/DATABASE_DESIGN.md`, `PROJECT_STATUS.md`.
