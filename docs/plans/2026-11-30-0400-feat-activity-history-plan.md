---
title: Activity and execution history - Plan
type: feat
date: 2026-11-30
topic: activity-history
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Activity and execution history - Plan

## Goal Capsule

- **Objective:** Each person sees their own agent runs (agent, time, status, duration, tools used, cost) without any message text. Owners see workspace-level counts only, never anyone's runs or private conversations.
- **Means:** Two read routes over the existing `executions`, `tool_calls` and `usage_records` tables (no new table, no migration), and an Activity page.
- **Product authority:** The owner's autonomous-run brief of 2026-11-30 (Step 2), `AGENT_BUILD_GUIDE.md` Slice 6.2, ADR-0005 decision 4.
- **Stop conditions:** 3 failed fix attempts on one failure.
- **Execution profile:** Branch `slice-6.2`, one independent reviewer, break-one-guard, browser check, merged to `main` and pushed.

## Product Contract

### Requirements

- R1. `GET /api/workspaces/{id}/activity?before=<run id>`: the caller's own runs in the workspace (executions of conversations they started), newest first, 25 a page, keyset paginated on (started_at, id). Each run: agent and its current name, version, status, the server's error code, start and end times, duration, the tools that ran (succeeded tool calls, by name), model calls and their estimated cost (unknown when a call's cost is unknown).
- R2. No message text, no tool arguments or results, no excerpts, anywhere in either response.
- R3. Nobody sees another person's runs, owners included (runs are as private as conversations). A cursor that is not one of the caller's own runs is refused with 422 `unknown_cursor`, so it cannot probe for others' runs.
- R4. `GET /api/workspaces/{id}/activity/summary?month=YYYY-MM`: owners only (members 403). The month's runs by status, how many people ran agents and how many agents ran. Counts only.
- R5. Status values come from the execution's own state (running, waiting_approval, succeeded, failed, cancelled, timed_out). A failed, stopped or timed-out run is never shown as answered.
- R6. Both routes are in the isolation matrix (the `usage` part, which takes `/activity` too).
- R7. An Activity page in the workspace sidebar.

### Assumptions (taken without the owner)

- The state transitions already exist and are enforced by the `executions` constraints (Slices 3.3 and 5.4): this slice shows them and adds no new state.
- The agent's current name is shown, not the name at the time of the run; deleting an agent deletes its runs (ADR-0005 decision 2), so a run always has an agent.
- Builder drafts are not runs (no execution): they appear in Usage, not Activity.
- Error codes are the server's own (never provider text), so they are safe to show.
- The owners' counts include the number of people who ran agents: a count, not who.
