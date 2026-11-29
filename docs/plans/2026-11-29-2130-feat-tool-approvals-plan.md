---
title: Approvals for Sensitive Tools - Plan
type: feat
date: 2026-11-29
topic: tool-approvals
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-plan-bootstrap
execution: code
---

# Approvals for Sensitive Tools - Plan

## Goal Capsule

- **Objective:** A sensitive tool never acts unless the person who owns the conversation approves that exact call, once, within 10 minutes. The person sees what the agent wants to do in plain words and decides; a denial or an expiry is told to the model as a structured refusal. The model can propose a memory note only this way.
- **Means:** A paused answer state, approval records bound to the validated arguments, Approve/Deny cards in the chat, a continuation that runs approved calls and asks the model once more, and one production sensitive tool, `save_memory_note`.
- **Product authority:** The owner's autonomous-run brief of 2026-11-29 (Step 3). `AGENT_BUILD_GUIDE.md` Slice 5.4, PRD TOOL-3, MEM-1. `docs/TOOL_REGISTRY.md`.
- **Stop conditions:** Stop and report if a test shows a sensitive call running without an approval, an approval reused, approved by anyone but the conversation's owner, applied to different arguments, or used after expiry; or if a third real Gemini call would be needed.
- **Execution profile:** One branch (`slice-5.4`). The owner's loop, at most 2 real Gemini calls.
- **Open blockers:** None.

---

## Product Contract

### Requirements

**Pausing**

- R1. When a reply asks for a sensitive tool that this version enabled, with valid arguments, the call does not run. It becomes a pending approval and the answer pauses: what the model wrote so far is kept and shown, the stream ends with the pending approvals, and nothing more is sent to the model.
- R2. Other calls in a reply that pauses are not run (`tool_skipped`). Several sensitive calls in one reply each get their own approval.
- R3. A sensitive tool may check a proposal before asking (for `save_memory_note`: memory on, note valid, no secret, room left). A proposal that fails gets its fixed error as the tool result at once, without asking the person.

**Deciding**

- R4. Only the person who owns the conversation can see and decide its approvals (the conversation's creator check; others get 404).
- R5. An approval shows the tool's name and a plain-text summary of its arguments. It can be approved or denied once. It expires 10 minutes after it was asked for (`TOOL_APPROVAL_MINUTES`), and an expired one cannot be approved.
- R6. An approval is bound to the exact validated arguments: the call that runs is the stored one, checked against its fingerprint. Nothing the person or the model sends can change it.
- R7. While an answer waits, the conversation takes no new message (`answer_waiting_approval`).

**Continuing**

- R8. Once no approval of the paused answer is pending, the person continues it. Approved calls run (through the tool's normal checks, timeout and output limit), and denied or expired ones get `approval_denied` or `approval_expired`. Then the model is called once with no tools, and its text completes the stored answer.
- R9. Every decision is recorded (who, when, decision) with the approval; every call that ran or was refused gets its `tool_calls` record. Arguments and summaries are removed from the approval once it is resolved.

**save_memory_note**

- R10. One production sensitive tool, `save_memory_note(text)`. It saves a memory note for the person in the conversation's agent, only after approval, through the existing memory rules (secret check, 30 × 300 caps, memory on/off). It is the only way the model can write memory (ADR-0008).
- R11. When `save_memory_note` is offered, the prompt tells the model it may propose a note, which the person must approve. Otherwise the rule stays: point to "Remember this".

**Interface and checks**

- R12. The chat shows each pending approval as a card ("The agent asks to use save memory note", the summary, the expiry time, Approve and Deny). After the last decision it continues the answer and streams it. A waiting conversation opened later shows its cards. Resolved approvals show their outcome in plain text under the answer.
- R13. The isolation matrix covers the new routes. Tests use a tests-only fake sensitive tool.
- R14. A real-provider check uses at most 2 Gemini calls: one approved save and one denied, in one answer.

### Scope Boundaries

- Approvals by anyone other than the conversation's owner (for example workspace owners approving for members): not built.
- Editing a proposal before approving: not built; deny and ask again.
- Expiry while nobody looks: approvals are marked expired when they are next read or decided. No background job.

### Assumptions (taken without the owner)

- "At most 2 real Gemini calls: one approved save, one denied" is read as 2 model requests. A paused answer needs one call to ask and one to continue, so the check asks for two notes in one message, approves one and denies the other, and continues once (2 calls). If the model asks for only one note, the denied path stays proven by the mock and is recorded.
- The answer is paused, not ended: the execution waits (`waiting_approval`, PRD USE-2) and is completed by the continuation, so the conversation keeps one answer per message.
- The continuation offers no tools, so an answer pauses at most once and ends in text.
- Low-risk calls in a reply that pauses are skipped, not run, so the continuation needs no stored tool results.
- Expired approvals are resolved by the same Continue step, so the model is told (`approval_expired`); the conversation stays blocked until then.
- Sensitive tools can now be enabled on an agent; each use still needs approval.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **`executions` gains status `waiting_approval` and a nullable `paused` JSON** (the text shown so far, token counts, and the paused reply's calls with ids, names and signatures). It is cleared when the answer continues. A partial unique index allows one waiting execution per conversation, and `finished_at` stays empty while running or waiting.
- KTD2. **`tool_approvals` table:** execution (cascading), conversation, workspace, person, agent and version, call id, tool name, status (`pending`, `approved`, `denied`, `expired`), validated arguments (JSON) and summary (both cleared on resolution), fingerprint, `expires_at`, `decided_at`, `decided_by`, `created_at`.
- KTD3. **`ToolSpec` gains optional `summary(arguments) -> str` and `precheck(context, arguments) -> str | None`.** The registry check requires a summary for sensitive tools.
- KTD4. **Routes under the conversation:** `GET …/approvals` (pending and resolved, for this conversation's waiting answer and recent ones), `POST …/approvals/{id}/decision` (`{"approve": bool}`), `POST …/approvals/continue` (a stream like `messages/stream`). `get_approval` scopes by the conversation, like `get_note`.
- KTD5. **The continuation rebuilds the prompt** (same version, history, question, knowledge and notes as a new message would), adds the assistant message with the paused calls and their results, and runs one model call with no tools through the existing `Run`.
- KTD6. **`save_memory_note` runs in its own session** with a `WorkspaceContext` rebuilt from the tool context, through `memory.service.create_note`, so the lock order, caps and secret check stay in one place.

### Implementation Units

- U1. Schema and migration `0015` (executions status and `paused`, `tool_approvals`), models, cascade tests.
- U2. Registry: summary and precheck, sensitive tools can be enabled, the fake sensitive tool, `save_memory_note` and its prompt rule, ADR-0008.
- U3. Runtime pause: pending approvals, skipped calls, the `approval` stream event, the non-stream response, refusing new messages while waiting.
- U4. Decisions and continuation: routes, expiry, binding by fingerprint, running approved calls, the continuation run, records; isolation part.
- U5. Chat cards and continuation in the frontend.
- U6. Real check script (2 calls), browser check, docs, status.
