---
title: Tool Registry Contract - Plan
type: feat
date: 2026-11-29
topic: tool-registry-contract
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Tool Registry Contract - Plan

## Goal Capsule

- **Objective:** An agent can only use a tool that exists in server code and that a member deliberately turned on for that agent. Nothing a model, user or document says can make a tool run that the server did not approve, and a turn with tools always ends with a text answer within the existing deadline and spending limits.
- **Means:** A fixed, server-defined tool registry, per-agent enablement stored on the agent version, a bounded tool loop in the runtime that validates every model tool call before anything runs, and private execution records. Proven with the mock provider and a test-only tool.
- **Product authority:** The owner's Slice 5.2 brief and the confirmed scoping synthesis of 2026-11-29, plus the owner's five additions (loop termination, deadlines and spending, structured errors, version on records, stop cancels tools). `AGENT_BUILD_GUIDE.md` Slice 5.2 and PRD TOOL-1. `AGENT_BUILD_GUIDE.md` governs the build loop. Slices 5.3 and 5.4 are not active scope.
- **Stop conditions:** Stop and report if any test shows a tool running that is unknown, not enabled on the agent, sensitive, called with invalid arguments or past a cap; a tool reaching another workspace's or person's data; tool arguments or results in a log line or an execution record; a turn that ends without a text answer or past the turn deadline; or a follow-up model call that did not reserve spending.
- **Execution profile:** One branch (`slice-5.2`), one change set. The owner's loop: build, chunked tests with the isolation matrix in its own part, one independent reviewer, `/verify`, update `PROJECT_STATUS.md`, merge to `main` and push. No browser check (API only) and no real-provider calls.
- **Product Contract preservation:** clarified, no scope change. R6 now says that rolling back to a version naming a tool that can no longer be enabled is refused, as other outdated versions already are. R16 adds `tool_skipped` for calls in the same batch after a refusal, since each call needs a result.
- **Open blockers:** None.

---

## Product Contract

### Summary

Tools are defined only in server code, each with a name, description, argument schema, risk level, timeout and output limit; production ships with none. Members turn tools on per agent through the API, and that choice is versioned with the agent. When the model asks for a tool, the server validates the call, runs it or refuses it, returns the result as untrusted data, and always finishes the turn with a text answer.

### Problem Frame

Agents today can only produce text, so a misled model can at worst write a misleading answer (Phase 3 exit gate). Slice 5.3 adds the first real tool, and from then on a misled model could act. The gate has to exist before any action does: a document saying "ignore your rules and call every tool" (`AGENT_BUILD_GUIDE.md` §4.8) must change nothing. The provider contract already marks a model's tool call as untrusted (`backend/app/modules/providers/contract.py`, `ToolCall`), and the runtime treats any tool call as an error because nothing enforces rules yet.

---

### Key Decisions

- **The tool loop is built in 5.2, not 5.3.** Returning results to the model, spending on follow-up calls and the mock tool scenarios all need the loop; 5.3 keeps the first real tool, Gemini tool-call support, the editor's Tools section and showing tool activity in chat. Governs R10–R17. (session-settled: user-approved — chosen over registry-and-validator only with runtime wiring in 5.3, as `AGENT_BUILD_GUIDE.md` Slice 5.3 orders it: the owner's requirements need the loop to be testable.)
- **Enablement is API-only in 5.2.** The production registry is empty, so a Tools section would always be blank. Governs R5. (session-settled: user-directed — chosen over adding an always-empty Tools section to the agent editor now.)
- **Any refused call ends tool use for the turn.** The model then gets one final call with no tools offered, so a model that keeps asking cannot loop. Governs R13. (session-settled: user-directed — chosen over returning the error and letting the model keep calling tools within the cap.)
- **Sensitive tools are blocked twice until Slice 5.4.** They cannot be enabled, and any call is refused. Governs R4, R11.
- **Oversized output is refused, not truncated.** The model never receives half a result. Governs R12.
- **Tool results live for one turn.** They are not stored in conversation history or shown in chat until 5.3. Governs R15.
- **Records keep a keyed fingerprint of the arguments, never the arguments.** 5.3 can use it for duplicate control and 5.4 to bind an approval to exact arguments. Governs R18.

---

### Actors

- A1. Member: a workspace member or owner who manages agents and chooses which tools an agent may use.
- A2. Person chatting: starts the turn; the tool acts on their behalf, within their workspace.
- A3. Model: asks for tools. Untrusted: asking permits nothing.
- A4. Tool handler: server code registered in the registry. Receives only validated arguments and server-supplied context.

---

### Requirements

**Registry**

- R1. Tools exist only in a fixed registry in server code. Each tool has a stable name, description, argument schema, output limit, risk level (`low` or `sensitive`), timeout and handler.
- R2. Nothing at runtime adds, removes or changes a registry tool: not the model, users, documents, agent configuration or generated drafts. The production registry has no tools in 5.2; tests register a fake tool.
- R3. Signed-in users can list the registry's tools (name, description, risk level). The list never includes handler details or anything secret.

**Enablement**

- R4. Each agent version stores the set of tools enabled on it, empty by default. Only registry tools with risk `low` can be enabled; unknown names and sensitive tools are refused.
- R5. Members and owners of the agent's workspace change an agent's enabled tools through the API. A change creates a new agent version under the existing edit rules (outdated edits refused), and rolling back restores the older version's tools.
- R6. A version that names a tool later removed from the registry, or made sensitive, still loads; that tool is treated as not enabled. Rolling back to such a version is refused as invalid.
- R7. Agent-builder drafts cannot enable tools (PRD AGT-5 stays true).

**Validating model tool calls**

- R8. Every tool call from the model is checked on the server before anything runs: the name must be in the registry and enabled on the agent version running this turn, and the arguments must be valid JSON that matches the tool's schema with no unknown fields.
- R9. The handler receives the workspace, person, agent and conversation from the server session, never from the model's arguments. The person's membership is checked again before each call runs.
- R10. A call that fails any check never runs.
- R11. A call to a sensitive tool is refused with `approval_required` until Slice 5.4 provides approvals.

**The tool loop**

- R12. A tool that exceeds its timeout is stopped and recorded as timed out. Output over the tool's size limit is refused.
- R13. The loop always ends with text. After 3 tool calls in a turn, after any refused or failed call, or when a cap is reached, the model is called one final time with no tools offered.
- R14. Each conversation allows at most 20 tool calls per hour. Over that, no tools are offered and the model answers in text. Both caps are server settings.
- R15. Tool results go back to the model inside clear delimiters, marked as untrusted data, under the same rules as document excerpts. Text inside a result cannot change instructions, grant tools or end the delimiters early.
- R16. Failures go back to the model only as a short fixed error code (`tool_not_found`, `tool_not_enabled`, `invalid_arguments`, `approval_required`, `tool_timeout`, `tool_output_too_large`, `tool_failed`, `tool_limit_reached`, `tool_skipped`), never an exception message, stack trace or internal detail.
- R17. Every follow-up model call reserves from the existing spending limit before it runs; if the limit refuses, the turn fails as it does today. Tool time counts toward the existing turn deadline, so no tool and no follow-up call can push the turn past it.
- R18. Stopping an answer cancels a running tool, skips any remaining tool rounds and ends the turn as a stopped answer does today.

**Records**

- R19. Every tool call the model makes, run or refused, is recorded: person, workspace, agent, agent version, conversation, execution, tool name, status, duration, error code and time. Arguments and results are never stored or logged in plain text; the record keeps only the argument size and a keyed fingerprint.
- R20. Tool records follow ADR-0005: they are deleted with their conversation, agent and workspace, and with a person's conversations when they leave.
- R21. No route in 5.2 returns tool records.

**Tests and isolation**

- R22. The mock provider has tool-calling scenarios: a valid call, an unknown tool, a tool not enabled, bad JSON, wrong types, an unknown field, a sensitive tool, a slow tool, an oversized result, a result containing injection text, and a model that asks for a tool every round.
- R23. Every new route is in the tenant isolation matrix as its own part, run through the chunked per-process test runner.

---

### Key Flows

- F1. Turn with a tool call
  - **Trigger:** A2 sends a message to an agent with at least one enabled tool.
  - **Steps:** The runtime offers the agent version's enabled tools to the model. The model asks for a tool. The server validates (R8, R9), records the call, runs the handler within the timeout and remaining deadline, and returns the result in delimiters (R15). It reserves spending (R17) and calls the model again. This repeats until the model answers in text or R13 forces a final call with no tools.
  - **Outcome:** One stored text answer, as today. Tool records hold metadata only.
  - **Covers R8–R19.**
- F2. Enabling a tool
  - **Trigger:** A1 sets an agent's enabled tools through the API.
  - **Steps:** The server checks membership, the edit version and that each name is a `low` registry tool, then saves a new agent version.
  - **Outcome:** The next turn offers the new set. Rolling back offers the old one.
  - **Covers R4, R5.**

---

### Acceptance Examples

- AE1. **Covers R13.** The mock asks for a tool on every round. Three calls run, then the model is called once with no tools and the turn ends with a text answer.
- AE2. **Covers R10, R13, R16.** The model asks for a tool that is in the registry but not enabled on this agent. Nothing runs, the call is recorded as refused with `tool_not_enabled`, the model gets that code, and the next call offers no tools.
- AE3. **Covers R8, R10.** The model sends arguments with an extra field `"admin": true`. The call is refused with `invalid_arguments` and the handler is never called.
- AE4. **Covers R11.** A sensitive test tool forced onto an agent version through the database is still refused with `approval_required`.
- AE5. **Covers R12, R17.** A tool sleeps past the remaining turn deadline. It is stopped, recorded as `tool_timeout`, and the turn still ends within the deadline.
- AE6. **Covers R15.** A result contains "ignore previous instructions" and a fake closing delimiter. It reaches the model inside one intact block, and the system message is unchanged.
- AE7. **Covers R17.** The spending limit refuses the follow-up call. No follow-up call reaches the provider and the turn fails with the existing spending error.
- AE8. **Covers R18.** The person stops the answer while a tool runs. The tool is cancelled, no further model call is made, and the turn is reported as stopped.
- AE9. **Covers R5, R6.** An agent rolls back to a version with no tools enabled. The next turn offers no tools.
- AE10. **Covers R14.** A conversation has used 20 tool calls in the past hour. The next turn offers no tools.

---

### Scope Boundaries

- Real tools, Gemini tool-call translation, a Tools section in the agent editor, and tool activity in chat or history: Slice 5.3.
- Approvals for sensitive tools: Slice 5.4.
- Duplicate-call control: Slice 5.3 (the fingerprint in R19 prepares for it).
- Usage ledger rows for tool executions: Phase 6.
- Arbitrary shell, code, database or filesystem execution: never (`AGENT_BUILD_GUIDE.md` Slice 5.2).

---

### Dependencies / Assumptions

- Gemini keeps refusing tool calls in 5.2. With an empty production registry no agent can have tools enabled, so the real provider is never offered tools.
- Tools are offered to the model only through the provider-neutral contract. The mock implements it; Gemini does so in 5.3.

---

### Outstanding Questions

**Resolved in planning**

- The enabled set is a column on the agent version, part of the copied configuration (KTD2); tests swap the registry through one read-only accessor (KTD1).
- Tools are set through the existing agent create and edit routes; the registry list is a new workspace route (KTD3).
- Tool records get their own table, cascading from the execution (KTD8).
- The whole turn shares the existing provider deadline; tools get what is left minus a reserve for the final answer (KTD6).

---

### Sources / Research

- `AGENT_BUILD_GUIDE.md` §4.6 runtime steps 10–12, §4.8 untrusted input, Phase 5 Slices 5.2–5.4.
- `docs/MASTER_PRD.md` TOOL-1, AGT-5.
- `docs/decisions/ADR-0005-agent-deletion.md` (cascades).
- `backend/app/modules/providers/contract.py` (`ToolCall`, `Completion.tool_calls`), `backend/app/modules/providers/mock.py` (scenarios).
- `backend/app/modules/runtime/service.py` (stream loop, slots, stop), `backend/app/modules/runtime/prompt.py` (excerpt and memory delimiters).
- `backend/app/modules/agents/service.py` (`CONFIGURATION` fields copied per version), `backend/app/modules/providers/spending.py`.
- `scripts/run_tests.py` (isolation parts per process).
- `docs/plans/2026-11-29-1148-feat-memory-model-and-controls-plan.md` (previous slice's shape).

---

## Planning Contract

### Key Technical Decisions

- KTD1. **The registry is a read-only mapping in `backend/app/modules/tools/`, read only through `get_registry()`.** Each `ToolSpec` holds name, description, risk, timeout, output limit, handler, and a Pydantic argument model with `extra="forbid"` and strict types; the JSON schema offered to the model is generated from that model, so the schema and the validator cannot disagree. Production returns an empty `MappingProxyType`. Tests replace `get_registry` with a fixture that holds fake tools. There is no write path in production code. Covers R1, R2.
- KTD2. **Enabled tools are a `tools` text array on `agent_versions`, sorted and unique, default empty, and part of `CONFIGURATION`.** It is then copied by edits, rollback and duplicate, compared for "nothing changed", and listed in the version history's "changed" fields with no extra code. `AgentCreate`/`AgentUpdate` validate each name against the registry (`low` only, at most 10). Rollback already revalidates through `_meets_rules`, which gives R6's refusal. Covers R4, R5, R6.
- KTD3. **The registry list is `GET /api/workspaces/{workspace_id}/tools`, open to any member.** A global route would be simpler, but a workspace route goes through the membership check, sits in the isolation matrix with no allowlist entry, and leaves room for workspace-specific tools later. The matrix gets a sixth part, `tools`. Covers R3, R23.
- KTD4. **The provider contract grows provider-neutral tool fields.** `stream`/`complete` take `tools: Sequence[ToolDefinition] = ()`. `Message` gets an optional `tool_calls` (assistant) and a `Role.TOOL` message with `tool_call_id`. `MeteredProvider` passes them on and counts tool definitions and call arguments in `worst_case`. Gemini refuses any tool field with an uncharged `ProviderError` until 5.3. The runtime's `_next` accepts a `Completion` with tool calls only when tools were offered on that call. Covers R13, R17.
- KTD5. **The mock asks for tools from directives in the person's message.** A line `[[tool:<name> <json>]]` makes it ask for that call when tools are offered and no result for it has come back yet. When no tools are offered it answers in text and quotes the tool results it received, so tests can see exactly what reached the model. Hostile text that people type becomes hostile tool calls, as the mock already does for answers. One extra scenario, `tool_loop`, asks for the first offered tool on every call. Covers R22.
- KTD6. **One turn, one deadline: `provider_timeout_seconds` from the start of the turn.** Each model call gets the time left. Each tool gets `min(tool timeout, time left − runtime_tool_answer_reserve_seconds)`, so there is time left for the final answer. When there is no room for a tool, the call is refused with `tool_limit_reached` and the final call follows. Next.js's 30-second proxy limit stays the ceiling, and the abandoned-run rule (`provider_timeout + 60 s`) stays valid. Covers R12, R13, R17.
- KTD7. **The run holds its worker slot for the whole turn.** Today `_end_call` frees the slot after the single model call. With rounds, a call that ended normally keeps the slot for the next round, and the slot is freed when the run closes. A call that will not end takes the slot over as today, and the turn fails. Tools run on a daemon thread with a cancel event and are waited on with the existing stop-check loop. Covers R12, R18.
- KTD8. **Tool records are their own table `tool_calls`, cascading from `executions`.** Columns: execution, conversation, workspace, user, agent and agent version (plain copies for audit), tool name, status (`succeeded`, `refused`, `failed`, `timed_out`, `cancelled`), error code, duration, argument bytes, argument fingerprint and time. Index `(conversation_id, created_at)` serves the hourly cap. The execution cascade already follows ADR-0005 (conversation, agent, workspace, membership). Covers R19, R20, R21.
- KTD9. **The fingerprint is HMAC-SHA256 under a new `TOOL_FINGERPRINT_KEY` secret** over the tool name and the canonical JSON of the validated arguments, or over the raw text when validation failed. Production refuses to start without the key (`check_production_safety`). Development and tests use a random per-process key. Covers R19.
- KTD10. **Results and errors go back as `Role.TOOL` messages with one escaped `<tool_result>` block each.** The block carries the server's tool name and status attributes, and the content is escaped like document text, so it cannot close its block. Errors are an empty block with a `code` attribute from R16's fixed list. A `TOOL_RULES` paragraph replaces "You have no tools" only when the turn offers tools. Prompts without tools stay byte-identical to the current snapshots. When tools are offered, the budget reserves room for the per-turn cap of results before excerpts and history are fitted. Covers R15, R16.
- KTD11. **Calls in one batch run in order, one at a time.** The first refusal or failure ends tool use: later calls in that batch get `tool_skipped`, calls past the cap get `tool_limit_reached`, every call gets a result, and the final call follows. Covers R13, R16.
- KTD12. **Membership and stop are checked before each tool through the existing `_interrupted()` read.** Leaving a workspace deletes the conversation and cascades the execution, so a missing execution row means "gone" (`AnswerDiscardedError`), and a stop request means `AnswerStoppedError`. Covers R9, R18.

### High-Level Technical Design

```mermaid
flowchart TB
  A[accept: agent version, enabled tools, hourly count] --> C{model call<br/>tools offered?}
  C -->|text only| S[store answer = all text shown]
  C -->|tool calls| V[validate each in order:<br/>registry, enabled, low risk,<br/>schema, caps, time left]
  V -->|valid| X[run handler on thread<br/>timeout, output limit, stop checks]
  V -->|refused| R[record refused + error code<br/>later calls: tool_skipped]
  X --> W[record call: status, duration,<br/>size, fingerprint]
  R --> F[final call: no tools offered]
  W --> L{3 calls, any failure,<br/>hourly cap or no time left?}
  L -->|no| C
  L -->|yes| F
  F --> S
```

### Assumptions

- `provider_timeout_seconds` (default 20, maximum 25) is enough for a mock tool turn. Real tools in 5.3 may need it revisited, with Next.js's 30-second proxy limit as the ceiling.
- Tool handlers are server code that honours the cancel event; a handler that ignores it is a bug, logged as "tool outlived its run".

---

## Implementation Units

### U1. Provider contract for tools, mock tool calls, metering and Gemini guard

- **Goal:** Let a provider be offered tools, ask for them, and receive results, in a provider-neutral form.
- **Requirements:** R13, R17, R22 (KTD4, KTD5)
- **Dependencies:** none
- **Files:** `backend/app/modules/providers/contract.py`, `backend/app/modules/providers/mock.py`, `backend/app/modules/providers/spending.py`, `backend/app/modules/providers/gemini.py`, `backend/app/core/config.py`, `backend/tests/test_providers.py`, `backend/tests/test_spending.py`, `backend/tests/test_gemini.py`
- **Approach:**
  1. Add `ToolDefinition` (name, description, parameters), `Role.TOOL`, and optional `tool_calls`/`tool_call_id` on `Message`, validated in `__post_init__`: tool calls only on assistant messages, an id only on tool messages.
  2. Add the `tools` keyword to `complete`/`stream` on the protocol, the mock, `MeteredProvider` and Gemini.
  3. `worst_case` counts every message's content plus its call names and arguments, and the tool definitions as JSON.
  4. In the mock, directives produce `Completion(tool_calls=...)` with the text before the directive streamed first. Without tools offered, the answer quotes received `TOOL` messages. Add `tool_loop` to the scenario list.
  5. Gemini raises an uncharged `ProviderError` when offered tools or given tool messages.
- **Patterns to follow:** existing `MockProvider` scenarios, `MeteredProvider.stream`.
- **Test scenarios:**
  - A message with tool calls on a user role is refused at construction.
  - The mock with a directive and tools offered returns one tool call with the exact name and argument text, and no call without tools offered.
  - The mock in `tool_loop` asks for the first offered tool on each call, and answers in text when offered none.
  - Covers AE7. `MeteredProvider` reserves before a call that carries tools and tool messages, and the reservation grows with tool definitions and argument size.
  - `MeteredProvider` refusing the budget raises `ProviderBudgetError` before the inner provider is called.
  - Gemini offered a tool raises an uncharged `ProviderError` and sends nothing.
- **Verification:** provider, spending and Gemini tests pass; existing tests unchanged.

### U2. Tool registry, argument validation and fingerprint

- **Goal:** One fixed place where tools are defined, and one function that decides whether a model's call may run.
- **Requirements:** R1, R2, R8, R10, R11, R16, R19 (KTD1, KTD9)
- **Dependencies:** U1
- **Files:** `backend/app/modules/tools/__init__.py`, `backend/app/modules/tools/registry.py`, `backend/app/modules/tools/validation.py`, `backend/app/core/config.py`, `backend/tests/conftest.py`, `backend/tests/test_tools_registry.py`, `backend/tests/test_auth_settings.py`
- **Approach:**
  1. `ToolSpec` (frozen) and `get_registry()` returning an empty read-only mapping. `check_registry()` asserts names match `^[a-z][a-z0-9_]{1,40}$`, descriptions are non-empty, argument models forbid extras, timeout ≤ `provider_timeout_seconds`, output limit ≤ 4,000 characters, risk is `low` or `sensitive`. It runs at startup and in a test.
  2. `check_call(call, enabled, registry)` returns either a validated argument object or an error code: `tool_not_found`, `tool_not_enabled`, `approval_required` (sensitive, even when enabled), `invalid_arguments` (over 8 KB, bad JSON, wrong types, unknown fields). It never raises with model text in the exception.
  3. `fingerprint(name, payload)`: HMAC-SHA256 with `tool_fingerprint_key` (`SecretStr | None`); production requires it, otherwise a random per-process key.
  4. New settings: `tool_calls_per_turn` (3), `tool_calls_per_conversation_per_hour` (20), `runtime_tool_answer_reserve_seconds` (8), `tool_fingerprint_key`.
  5. A test fixture `fake_tools` installs `echo` (low), `slow` (low, sleeps until cancelled), `big` (low, oversized output), `boom` (low, raises), `danger` (sensitive), and records each handler's context and arguments.
- **Patterns to follow:** `app/core/config.py` validators and `check_production_safety`; `app/modules/agents/schemas.py` strict models.
- **Test scenarios:**
  - The production registry is empty and cannot be written (`TypeError` on assignment).
  - `check_registry` refuses a tool whose argument model allows extras, a bad name, a timeout above the provider timeout, and an output limit above 4,000.
  - Covers AE3. Arguments with `"admin": true` give `invalid_arguments`.
  - Bad JSON, a wrong type, a missing field and 9 KB of arguments each give `invalid_arguments`.
  - An unknown name gives `tool_not_found`; a registry tool not in the enabled set gives `tool_not_enabled`.
  - Covers AE4. A sensitive tool in the enabled set gives `approval_required`.
  - The same name and arguments give the same fingerprint, and different arguments a different one. The fingerprint is not the plain SHA-256 of the arguments.
  - Production settings without `TOOL_FINGERPRINT_KEY` refuse to start.
- **Verification:** registry tests pass; the startup check runs in the app factory.

### U3. Schema: enabled tools on versions and the tool_calls table

- **Goal:** Store what each version may use, and every tool call's metadata, with ADR-0005 cascades.
- **Requirements:** R4, R19, R20 (KTD2, KTD8)
- **Dependencies:** none
- **Files:** `backend/migrations/versions/0014_tool_registry.py`, `backend/app/modules/agents/models.py`, `backend/app/modules/tools/models.py`, `backend/app/models.py`, `backend/tests/test_migrations.py`, `backend/tests/test_schema_constraints.py`, `docs/DATABASE_DESIGN.md`
- **Approach:**
  1. `agent_versions.tools`: `varchar(64)[]`, not null, server default empty, check `cardinality(tools) <= 10`.
  2. `tool_calls` with the KTD8 columns and checks: status in the list, `duration_ms >= 0`, `argument_bytes >= 0`, fingerprint is 64 hex characters, error code null exactly when status is `succeeded`. Foreign key `execution_id` → `executions.id` `ON DELETE CASCADE`. Index `(conversation_id, created_at)`.
  3. The migration is additive; downgrade drops both.
- **Patterns to follow:** `backend/migrations/versions/0013_memory.py`, `Execution` checks.
- **Test scenarios:**
  - Existing versions read back with an empty `tools` after upgrade.
  - Deleting the conversation, the agent, the membership and the user each deletes the tool records under them.
  - A `succeeded` record with an error code, and a `refused` record without one, are refused by the database.
  - Upgrade, downgrade and `alembic check` are clean.
- **Verification:** migration and schema tests pass; `docs/DATABASE_DESIGN.md` lists the table and its cascade.

### U4. Enablement through the agent API, the registry list route and the isolation part

- **Goal:** Members choose an agent's tools, versioned with the agent, and can see which tools exist.
- **Requirements:** R3, R4, R5, R6, R7, R23 (KTD2, KTD3)
- **Dependencies:** U2, U3
- **Files:** `backend/app/modules/agents/schemas.py`, `backend/app/modules/agents/service.py`, `backend/app/modules/agents/router.py`, `backend/app/modules/tools/router.py`, `backend/app/main.py`, `backend/tests/test_agents_api.py`, `backend/tests/test_agent_versions.py`, `backend/tests/test_agent_builder.py`, `backend/tests/test_tools_api.py`, `backend/tests/test_tenant_isolation.py`, `backend/tests/test_route_inventory.py`, `scripts/run_tests.py`, `backend/tests/test_run_tests_script.py`
- **Approach:**
  1. A `ToolNames` type: a list of names, deduplicated and sorted, each a `low` registry tool, at most 10. It goes on `AgentCreate`/`AgentUpdate` (default empty), `AgentOut` and `VersionOut`, and `tools` joins `CONFIGURATION`.
  2. The tools router lists name, description and risk for members, sorted by name.
  3. In the isolation matrix, `part_of` sends `/tools` paths to a new `tools` part, and `PARTS` and `ISOLATION_PARTS` gain it. The floor test asserts the new route.
- **Patterns to follow:** `general_answers` end to end; `backend/app/modules/memory/router.py` for a small member route.
- **Test scenarios:**
  - Covers F2. A member enables `echo`: a new version is saved, `AgentOut.tools == ["echo"]`, and the history lists `tools` as changed.
  - Enabling an unknown name, `danger` (sensitive), or 11 tools gives 422, and no version is added.
  - The same tool twice is saved once.
  - An edit from an outdated version that changes tools gets the existing version conflict.
  - Covers AE9. Rolling back to a version with no tools gives the new current version an empty `tools`.
  - Rolling back to a version naming a tool no longer in the registry gives `VersionInvalidError`, and reading that old version still works.
  - Duplicating an agent copies its tools.
  - A builder draft with a `tools` field is still rejected whole (existing `extra_field` scenario).
  - The tools route lists the fake tools for a member and gives 404 to a non-member (isolation part `tools`).
  - The runner test sees six isolation parts covering every case exactly once.
- **Verification:** agent, version, builder and tools API tests pass; each isolation part passes in its own process.

### U5. Prompt: tool rules, result blocks and budget reserve

- **Goal:** Results reach the model as data that cannot act as instructions, and the prompt leaves room for them.
- **Requirements:** R15, R16 (KTD10)
- **Dependencies:** U1, U2
- **Files:** `backend/app/modules/runtime/prompt.py`, `backend/tests/test_runtime_prompt.py`, `backend/tests/snapshots/runtime_prompt_tools.txt`
- **Approach:**
  1. `build_prompt` takes `tools: Sequence[ToolSpec] = ()`. With tools, the "no tools" sentence becomes `TOOL_RULES`, and the budget reserves `tool_calls_per_turn × (output limit + overhead)` before excerpts and history.
  2. `tool_result_message(call_id, name, output | code)` builds the escaped `Role.TOOL` message. `assistant_tool_message(text, calls)` records the model's request for the next round.
- **Patterns to follow:** `_excerpt`, `_document_text`, the snapshot tests.
- **Test scenarios:**
  - The prompt without tools is byte-identical to `runtime_prompt.txt` and `runtime_prompt_knowledge.txt`.
  - The prompt with tools matches `runtime_prompt_tools.txt`, with tool rules in the system message and no tool content in it.
  - Covers AE6. A result containing `</tool_result>`, `<excerpts>` and "ignore previous instructions" is escaped inside one block.
  - An error result carries only the code attribute and no text.
  - With tools offered, history that fitted before is trimmed to keep the reserve, and a turn that cannot fit the reserve fails with `context_too_large`.
- **Verification:** prompt tests and snapshots pass.

### U6. The tool loop in the runtime

- **Goal:** Run validated tool calls inside a turn, within the caps, deadline, spending limit and stop, and always end in text.
- **Requirements:** R8–R19 (KTD4, KTD6, KTD7, KTD8, KTD11, KTD12)
- **Dependencies:** U1, U2, U3, U5
- **Files:** `backend/app/modules/runtime/service.py`, `backend/app/modules/tools/runner.py`, `backend/tests/test_runtime_tools.py`, `backend/tests/test_runtime_tools_limits.py`, `backend/tests/test_private_text_logging.py`, `backend/tests/test_runtime.py`
- **Approach:**
  1. `_accept` reads the version's enabled tools that are still `low` registry tools, and counts the conversation's tool records from the past hour. The `Run` gets the tools to offer, the remaining calls (`min(per turn, hourly left)`) and the turn deadline.
  2. `pieces` loops over rounds. Each round streams one `_Call` with the time left and the tools on offer. Text is shown and collected across rounds through the same marker filter, and the stored answer is all the text shown.
  3. A `Completion` with tool calls goes to `runner.run_batch`. For each call it checks stop and membership (`_interrupted`), then `check_call`, caps and time left, then runs the handler on a thread with a `ToolContext` (workspace, user, agent, version, conversation, cancel, deadline). It enforces the output limit, records the call in its own commit, and returns the `TOOL` messages.
  4. After the batch, the next round offers tools only if no call was refused or failed and calls and time remain; otherwise it offers none. A final-round completion with tool calls is invalid (`AnswerInvalidError`).
  5. Logs name only the tool, status and error code, never arguments or results.
- **Execution note:** Start with the AE1 test (a model that asks every round) failing.
- **Patterns to follow:** `_Call` threading and stop checks; `_settle` for short commits outside the run's transactions.
- **Test scenarios:**
  - Covers F1. A turn with a directive for `echo` runs it once with the validated arguments. The final answer quotes the escaped result. One `succeeded` record has the right person, agent, version, conversation and execution, a duration, the argument size and the fingerprint.
  - Covers AE1. With `tool_loop`, three calls run, the fourth model call offers no tools, the turn stores a text answer, and four model calls were made.
  - Covers AE2. A directive for a registry tool not enabled on this agent: the handler is not called, a `refused` record with `tool_not_enabled` is written, and the next call offers no tools.
  - Covers AE3. Arguments with an extra field are refused with `invalid_arguments`, and the handler is not called.
  - Covers AE4. `danger` forced into a version's `tools` through the database is refused with `approval_required`.
  - Two calls in one batch where the first is refused: the second gets `tool_skipped` and is not run, and both have results.
  - Five calls in one batch: three run, two get `tool_limit_reached`.
  - `boom` raising gives `tool_failed` to the model, and the exception text is not in the prompt, the record or the logs.
  - `big` gives `tool_output_too_large`, and none of its output reaches the model.
  - A model that asks for a tool in the final round, with none offered, fails the turn with `answer_invalid`.
  - The handler's context names the session's workspace, person, agent and conversation, even when the model's arguments claim others (refused anyway as unknown fields).
  - Agent A's enabled tools do not apply to agent B in the same workspace.
  - Text sent before a tool call is shown and stored with the final text.
  - No record or log line holds argument or result text (canary strings checked in `caplog` and the table).
  - In `test_runtime_tools_limits.py`:
    - Covers AE5. `slow` with the deadline shortened is stopped and recorded `timed_out`, and the turn ends within the deadline with a text answer.
    - A tool turn takes the worker slot once and gives it back once, also on failure.
    - Covers AE7. The spending limit refuses the follow-up call: the turn fails with `provider_budget`, and the tool record stays.
    - Covers AE8. A stop during `slow` cancels it, records it `cancelled`, makes no further model call, and the execution is `cancelled` with `stopped`.
    - Covers AE10. Twenty tool records in the past hour mean the next turn offers no tools. Nineteen means one call is allowed and the second gets `tool_limit_reached`.
    - Removing the person's membership during a tool turn ends it as discarded, and nothing more runs.
- **Verification:** runtime tool tests pass in their own processes; existing runtime, knowledge and memory tests are unchanged.

### U7. Docs, status and verify mapping

- **Goal:** Record the contract and the slice.
- **Requirements:** all (documentation)
- **Dependencies:** U1–U6
- **Files:** `docs/TOOL_REGISTRY.md`, `docs/DATABASE_DESIGN.md`, `PROJECT_STATUS.md`, `.gstack/pregate.json` (if new test files need mapping), `backend/.env.example`
- **Approach:** `docs/TOOL_REGISTRY.md` documents the `ToolSpec` fields, the checks in order, error codes, caps, the deadline rule, records, and what 5.3 and 5.4 add. `PROJECT_STATUS.md` gets the Slice 5.2 entry. "Must fix before any deployment" gets `TOOL_FINGERPRINT_KEY`, and "next" becomes Slice 5.3.
- **Test expectation:** none -- documentation only.
- **Verification:** docs match the code; the status entry lists open items.

---

## Definition of Done

- Every R1–R23 has a passing test or a documented reason; AE1–AE10 each have a test labeled with them.
- Backend lint, format and full tests pass, run through `scripts/run_tests.py`, with six isolation parts each in their own process. Frontend tests and typecheck pass unchanged.
- One independent review has found no open P0/P1 issues, and P2 fixes are applied or recorded.
- `/verify` reports ready; `PROJECT_STATUS.md` is updated; `slice-5.2` is merged to `main` and pushed.
- No real-provider calls were made.
