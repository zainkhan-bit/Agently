---
title: First Tools End-to-End - Plan
type: feat
date: 2026-11-29
topic: first-tools
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# First Tools End-to-End - Plan

## Goal Capsule

- **Objective:** A member can turn on a calculator and a current date/time tool for an agent in its editor. The agent then uses them with the real model to answer math and date questions correctly, and the person sees in the chat which tool was used. Nothing reaches the network or files, and an agent without tools answers without them.
- **Means:** Two built-in low-risk tools in the Slice 5.2 registry, Gemini function calling in the adapter, a Tools section in the agent editor, and "Used …" lines under answers.
- **Product authority:** The owner's autonomous-run brief of 2026-11-29 (Step 2). `AGENT_BUILD_GUIDE.md` Slice 5.3 and PRD TOOL-2. `docs/TOOL_REGISTRY.md` is the contract this builds on. Slice 5.4 is not active scope.
- **Stop conditions:** Stop and report if a test shows a tool running outside the 5.2 checks, evaluating code (`eval`, `exec`, `compile`, attribute access, imports), touching the network or files, or if a third real Gemini call would be needed.
- **Execution profile:** One branch (`slice-5.3`). The owner's loop: plan (no document review), build, one independent reviewer, fix P0–P2, record P3, break one guard, browser check of the editor and chat, pregate mapping, docs, `/verify`, at most 3 real Gemini calls, merge, push, delete the branch.
- **Open blockers:** None.

---

## Product Contract

### Summary

Two tools become available: `calculator` (arithmetic on a typed expression, parsed by a small safe parser) and `current_time` (the current date and time in a named time zone). Members enable them per agent in a new Tools section of the agent editor. Gemini receives the enabled tools as function declarations and its function calls go through the existing checks. Each answer that used a tool shows "Used calculator" (or similar) in plain text.

### Requirements

**Tools**

- R1. `calculator` takes one expression of at most 200 characters with numbers, `+ - * / % ^` (also `**`), parentheses, unary signs, and the functions `sqrt`, `abs` and `round`. It is parsed by a hand-written parser with no `eval`, `exec`, `compile`, names or attributes. Limits: 100 tokens, nesting depth 20, exponents up to 1,000 in size, results up to 1e100 in size. A bad or over-limit expression returns a short fixed error text, never a crash.
- R2. `current_time` takes an optional IANA time zone name (default `UTC`). It returns the date, time, weekday and UTC offset. An unknown zone returns a fixed error text.
- R3. Both tools are `low` risk, take at most 2 seconds, return at most 200 characters, and use no network, files or database.

**Gemini**

- R4. The adapter sends the offered tools as function declarations and turns the model's function calls into provider-neutral tool calls, with their thought signatures kept and sent back. Tool results go back as function responses. Without tools offered, earlier tool calls and results in the history are sent as plain text.
- R5. Everything Gemini returns stays untrusted: malformed function calls are a provider error, and every call still passes the 5.2 checks.

**Editor and chat**

- R6. The agent editor (new and edit) has a Tools section listing the registry's tools with a checkbox each. Saving stores the choice on the agent version. If the list cannot be loaded, the section says so and an edit leaves the agent's tools unchanged.
- R7. Each answer that used tools shows "Used calculator" (names in plain text, once each, in order) in the chat, live and in history.

**Check**

- R8. A real-provider check uses at most 3 Gemini calls, with made-up text, on a temporary server with `MODEL_PROVIDER=gemini` for that process only.

### Acceptance Examples

- AE1. **Covers R1.** `2 + 3 * 4` gives `14`; `(2+3)^2` gives `25`; `sqrt(2)` gives `1.41421356237`; `1/0` gives `Error: division by zero`; `__import__('os')` and `2**99999` give fixed errors.
- AE2. **Covers R2.** `Asia/Karachi` at 2026-11-29 13:00 UTC gives `2026-11-29 18:00 (Sunday), UTC+05:00, Asia/Karachi`; `Mars/Base` gives `Error: unknown time zone`.
- AE3. **Covers R4, R7.** A Gemini reply with a `functionCall` for `calculator` runs it. The follow-up request carries the function call with its signature and the function response, and the stored answer shows "Used calculator".
- AE4. **Covers R6.** Editing only the name of an agent whose enabled tool has left the registry still saves.

### Scope Boundaries

- Approvals and sensitive tools: Slice 5.4.
- Showing failed or refused tool calls in the chat: not built; only tools that gave a result are listed.
- Units, currency, symbolic math: not built.

### Assumptions (taken without the owner)

- Real-provider check: "at most 3 real Gemini calls" is read as 3 model requests. A question that uses a tool needs two (ask, then answer), so the check asks one question that needs both tools in one reply (2 calls), plus one question to an agent without tools (1 call). That covers all three asked behaviours in 3 calls.
- Function declarations use Gemini's `parameters` field with the schema reduced to its OpenAPI subset (`type`, `properties`, `required`, `description`, `enum`, `items`, lengths and bounds). Titles, defaults and `additionalProperties` are dropped, since the server enforces them anyway.
- Calculator errors are tool output ("Error: …"), not a `tool_failed` code, so the model can explain them; they are recorded as succeeded calls.
- "Used …" lists only calls that gave a result (status `succeeded`), and uses the tool name with underscores shown as spaces ("Used current time").
- The answer stored is all the model's text across rounds (Slice 5.2 behaviour), so Gemini's text before a function call is kept.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **The calculator is a recursive-descent parser over a regex tokenizer, computing with floats.** Integer powers are capped before computing and overflow is caught. Output: integers up to 1e15 without a decimal point, otherwise 12 significant digits.
- KTD2. **`ToolCall` gains an opaque `signature` field (not in repr).** Only adapters read it. `worst_case` counts it.
- KTD3. **`tools_used` comes from `tool_calls` joined to the execution that stored the answer.** It is added in `messages_out` beside `sources`, so the send, stream and history responses all carry it with no new route.
- KTD4. **The editor sends `tools` only when the set changed,** so an unrelated edit never fails on a tool that left the registry.

### Implementation Units

### U1. Built-in tools

- **Files:** `backend/app/modules/tools/builtin.py` (new), `backend/app/modules/tools/registry.py`, `backend/tests/test_builtin_tools.py` (new), `backend/tests/test_tools_registry.py`, `backend/tests/test_tools_api.py`
- **Approach:** a tokenizer and parser with explicit limits, and a `current_time` that uses `clock.now()` and `zoneinfo` with a name pattern. Register both in `_TOOLS`. Test-only registries still replace it whole.
- **Tests:** AE1 and AE2 cases; every limit (length, tokens, depth, exponent, result, unknown names, attribute syntax); `check_registry` passes; the production registry lists exactly the two tools.

### U2. Gemini function calling

- **Files:** `backend/app/modules/providers/{contract,gemini,spending}.py`, `backend/tests/test_gemini.py`, `backend/tests/test_spending.py`
- **Approach:** in `request`, add function declarations and `toolConfig` AUTO when tools are offered. Assistant messages become `model` turns with text and `functionCall` parts (with `thoughtSignature`), and consecutive tool messages become one `user` turn of `functionResponse` parts. Without tools offered, the history is flattened to text. In `_parse`, collect function calls, validate their shape and generate ids when absent. The 5.2 refusal is removed.
- **Tests:** the exact request with tools; the exact follow-up request; a streamed function call becomes a `Completion` with tool calls and a signature; malformed calls are provider errors; the flattened history without tools; the reservation counts signatures.

### U3. Tools used on answers

- **Files:** `backend/app/modules/conversations/{schemas,service}.py`, `backend/tests/test_runtime_tools.py`
- **Tests:** an answer after `echo` lists `["echo"]` in send, stream and history; refused calls are not listed; answers without tools list nothing.

### U4. Editor Tools section and chat line

- **Files:** `frontend/src/features/agents/{AgentForm,EditAgent,NewAgent,DescribeAgent,types}.ts*`, `frontend/src/features/agents/tools.ts` (new), `frontend/src/features/chat/{ChatView,types}.ts*`, tests `frontend/src/features/agents/agents.test.tsx`, `frontend/src/features/chat/chat.test.tsx`
- **Tests:** checkboxes reflect and change the agent's tools; a failed list says so and the edit omits `tools`; the chat shows "Used calculator" live and in history.

### U5. Real-provider check, browser check, docs

- **Files:** `backend/scripts/tools_check.py` (new), `backend/tests/test_tools_check_script.py` (new), `docs/manual-checks/tools-browser-check.js` (new), `docs/TOOL_REGISTRY.md`, `PROJECT_STATUS.md`, `.gstack/pregate.json`
- **Approach:** the script registers a throwaway account against a running server, creates an agent with both tools, asks one question that needs both, and checks "Used calculator" and "Used current time" and the right numbers. It then creates an agent without tools and checks that the answer has no "Used" line. It enforces `--max-calls 3` and plans its calls in a dry run.

### Definition of Done

- R1–R8 have tests or a recorded check. Backend and frontend checks pass, with the isolation parts each in their own process.
- One independent review with no open P0–P2. Break-one-guard caught. Browser check passed. `/verify` ready. Merged and pushed.
