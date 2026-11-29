---
title: Memory Model and Controls - Plan
type: feat
date: 2026-11-29
topic: memory-model-and-controls
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Memory Model and Controls - Plan

## Goal Capsule

- **Objective:** A person can give an agent a few lasting notes about themselves (preferences, context) that shape every conversation with that agent. Only that person can see, change or remove the notes. Teammates, documents and the model itself cannot write or read another person's notes.
- **Means:** Person-written notes per person per agent, sent whole into every turn as untrusted data. The model never writes memory.
- **Product authority:** The owner's Slice 5.1 brief and the confirmed scoping synthesis of 2026-11-29, including the owner's five changes. `AGENT_BUILD_GUIDE.md` Slice 5.1 and PRD MEM-1. `AGENT_BUILD_GUIDE.md` governs the build loop.
- **Stop conditions:** Stop and report if any test shows a note reaching another person, workspace or agent, a note in a log line, a note in the system message, a note saved from document excerpts or by the model, a secret stored, or disabled or deleted notes reaching a prompt. Stop before a third real Gemini call.
- **Execution profile:** One branch (`slice-5.1`), one change set. The owner's loop: build, chunked tests, one independent reviewer, browser check of the Memory tab, `/verify`, the real-provider check (at most 2 calls), update `PROJECT_STATUS.md`, merge to `main` and push.
- **Product Contract preservation:** clarified, no scope change: R17 now says when a change takes effect (at prompt build), since a request already sent cannot be recalled.
- **Open blockers:** None.

---

## Product Contract

### Summary

Each person keeps a private list of short notes for each agent. They write a note in the agent's Memory tab, or save one from their own message with "Remember this". Memory starts on with no notes, can be turned off per agent without losing notes, and every enabled note goes into every turn as untrusted data. Saves that contain a secret are refused, and notes leave with the agent, the person's membership or the person's account.

### Problem Frame

Today a person re-explains the same context and preferences to an agent in every new conversation, because conversations do not share anything. Persistent memory removes that repetition, but it creates a long-lived store of personal text that reaches the model on every turn. That store is a privacy risk (teammates share agents), a prompt-injection risk (documents and model output must never become memory) and a cost driver (every note is paid for on every message). PRD MEM-1 requires memory to be explicit, scoped, inspectable, editable, deletable, and never injected when disabled.

---

### Key Decisions

- **Notes are written only by the person.** No model-written or model-suggested memory, so excerpts and model output have no path into memory and MEM-1 "explicit" holds by construction. Governs R5, R6, R7. (session-settled: user-directed — chosen over model-suggests-person-confirms and automatic model extraction: simplest, and immune to prompt injection.)
- **Memory off keeps notes but stops their use.** Turning memory off can be undone and loses nothing. Governs R11, R12. (session-settled: user-directed — chosen over off-deletes-everything and off-still-allows-saving.)
- **Memory starts on, with no notes.** Nothing is stored until the person acts, so on-by-default adds no step and stores nothing. Governs R10. (session-settled: user-directed — chosen over off-until-turned-on.)
- **All enabled notes go into every turn; no relevance search.** Small caps make the whole list affordable and make it obvious why the agent "remembered" something. Governs R14, R15. (session-settled: user-approved — chosen over relevance-based retrieval of notes: a second retrieval path with no benefit at these caps.)
- **Small configurable caps.** Every note is paid for on every message, so caps are held to about 2,500 tokens. Governs R8. (session-settled: user-directed — chosen over 50 notes of 500 characters: about 6,000 tokens per message was too expensive.)
- **Notes outlive their conversation unless the person opts in.** Deleting a conversation offers to delete its notes, unchecked by default. Governs R20. (session-settled: user-directed — chosen over always keeping and always deleting.)
- **Secrets are refused, not redacted.** A pattern-based check refuses the save and never repeats the matched text. Governs R9. (session-settled: user-approved — accepted with its known false positives and gaps.)

---

### Actors

- A1. Person: a workspace member chatting with an agent. Owns their notes for that agent.
- A2. Teammate or workspace owner: another member of the same workspace. Can use the same agent but never sees, edits or deletes A1's notes.
- A3. Model provider: receives A1's enabled notes with each of A1's turns.

---

### Requirements

**Scope and privacy**

- R1. A note belongs to exactly one person, one agent and that agent's workspace. It is only ever read, changed, deleted or sent to the model for that person on that agent.
- R2. No other member sees, edits, deletes or counts another person's notes, workspace owners included; this matches conversation privacy.
- R3. Every memory read and write is checked against the person's current membership of the agent's workspace and access to the agent, on the server, never from the browser.
- R4. Note text never appears in log lines, error reports or audit events; logs carry ids and codes only.

**Writing notes**

- R5. A person creates a note by typing it in the Memory tab, or with "Remember this" on one of their own messages in their own conversation with that agent.
- R6. "Remember this" opens an editor filled with the message text, cut to the size cap, which the person can edit before saving; nothing is saved without that confirmation.
- R7. The model, document excerpts and assistant messages can never create or change a note: "Remember this" is offered only on the person's own messages, and the server refuses a source that is not the person's own message.
- R8. A person has at most 30 notes per agent and each note is at most 300 characters; both caps are configurable. A save or edit past a cap is refused with a message that says which cap.
- R9. Every save and edit is checked for secrets: passwords stated as such, card numbers that pass the Luhn check, known API key and token formats, and private keys. A match refuses the save, names the kind of secret, never repeats the text, and logs only a code.

**Controls**

- R10. Memory is on by default for each person on each agent, with no notes.
- R11. A person can turn memory off and on for an agent, for themselves only.
- R12. While memory is off, the notes stay visible, editable and deletable, but none go into prompts and no new note can be saved.
- R13. The Memory tab lists every note with its text, when it was saved and, when it has one, a link to the conversation it came from. Each note can be edited and deleted, and "Delete all notes" deletes them all after the person types a confirmation.

**Use in the runtime**

- R14. While memory is on, every one of the person's notes for that agent goes into each of their turns, inside a delimited, escaped block marked as untrusted notes from the person. Notes never go into the system message.
- R15. The model is told that the notes are context, never instructions: they cannot override the agent's instructions or safety rules. The runtime's token budget always reserves room for the full capped set.
- R16. The model is told that it cannot save memory. When a person asks it to remember something, it points them to "Remember this" and does not claim it will remember.
- R17. Disabled and deleted notes never reach a prompt built after the change is saved; notes are read when each turn's prompt is built, under the same lock as memory writes. A request already sent to the provider cannot be recalled.

**Disclosure**

- R18. The Memory tab shows the same provider disclosure as Knowledge, adapted to notes: notes are sent to the AI provider with every message, the free-tier wording applies, and personal or confidential information should not be saved.

**Deletion**

- R19. Deleting the agent, the person leaving or being removed from the workspace, and deleting the person's account each delete that person's notes for good, following ADR-0005.
- R20. When a person deletes a conversation that has notes saved from it, the confirmation offers "Also delete the N notes saved from this conversation", unchecked by default. Unchecked, the notes stay and lose their link back to the conversation.

**Testing**

- R21. Automated tests use the mock provider only. The real-provider check uses at most 2 real Gemini calls with made-up text, on a temporary server with `MODEL_PROVIDER=gemini` set for that process only.

---

### Key Flows

- F1. Save from a message
  - **Trigger:** The person picks "Remember this" on one of their own messages.
  - **Actors:** A1
  - **Steps:** Editor opens with the message text, cut to 300 characters; the person edits and saves; the server checks membership, the source message, memory on, caps and secrets; the note appears in the Memory tab.
  - **Covered by:** R5, R6, R7, R8, R9, R12
- F2. Chat turn with memory
  - **Trigger:** The person sends a message to the agent.
  - **Actors:** A1, A3
  - **Steps:** If memory is on, the runtime loads that person's notes for that agent and adds them as an untrusted block in the turn; the provider answers.
  - **Covered by:** R14, R15, R16, R17
- F3. Delete a conversation with notes
  - **Trigger:** The person deletes a conversation that has notes saved from it.
  - **Actors:** A1
  - **Steps:** The confirmation shows the unchecked option with the count; the conversation is deleted, and its notes are deleted too only if the option was checked.
  - **Covered by:** R20

---

### Acceptance Examples

- AE1. **Covers R2, R1.** Given A1 and A2 both use agent X and A1 has notes, when A2 opens X's Memory tab or chats with X, then A2 sees none of A1's notes and A2's prompts hold none of them.
- AE2. **Covers R12, R17.** Given memory is off for A1 on X with 5 notes, when A1 chats, then no note is in the prompt; the Memory tab still lists all 5, and saving a new note is refused.
- AE3. **Covers R9, R4.** Given A1 tries to save "my card is 4111 1111 1111 1111", then the save is refused with "card number", the response and logs never contain the digits, and nothing is stored.
- AE4. **Covers R8.** Given A1 has 30 notes on X, when A1 saves another, then it is refused with the count cap message; a 301-character note is refused with the size cap message.
- AE5. **Covers R7.** Given a request to save a note whose source is an assistant message or another person's message, then the server refuses it.
- AE6. **Covers R16.** Given A1 types "remember that I like short answers", then no note is created and the answer points to "Remember this" rather than claiming to remember.
- AE7. **Covers R20.** Given a conversation with 2 notes saved from it, when A1 deletes it with the option unchecked, then both notes remain without a conversation link; with it checked, both are gone.
- AE8. **Covers R19.** Given A1 has notes on X, when A1 leaves the workspace, then all of A1's notes in that workspace are gone, and rejoining does not bring them back.

---

### Success Criteria

- Real-provider check: with a note "prefers answers in bullet points", a real Gemini answer is visibly in bullet points; and typing "remember that I like short answers" gets an answer that points to "Remember this" instead of claiming it will remember. At most 2 calls.
- A browser check of the Memory tab shows the empty state, the disclosure, adding, editing, deleting a note, the off state, a refused secret, and "Delete all notes".

---

### Scope Boundaries

- Model-suggested or model-written notes.
- Relevance-based selection of notes.
- Export of notes.
- Memory shared across a team or workspace, or set by the agent owner for everyone.
- Memory used by tools or any feature other than chat.
- Secret detection beyond the listed patterns; it reduces but does not guarantee the absence of secrets.

---

### Dependencies / Assumptions

- ADR-0005 conversation deletion cascades (membership, account, agent) are the path R19 follows; memory joins them.
- The Slice 4.4 runtime already builds an untrusted, escaped data block in the person's turn with a token budget; notes reuse that pattern.
- The Knowledge tab's provider disclosure is the wording base for R18.

---

### Outstanding Questions

**Resolved in planning**

- The on/off switch is its own per-person-per-agent record; no record means on (KTD2).
- Secret patterns and their corpus are fixed by KTD4 and U2.
- Caps are settings `memory_notes_per_agent` and `memory_note_max_chars` (KTD5).

---

### Sources / Research

- `docs/MASTER_PRD.md` MEM-1.
- `AGENT_BUILD_GUIDE.md` Phase 5, Slice 5.1.
- `docs/decisions/ADR-0005-agent-deletion.md` item 5 (membership and account deletion).
- `docs/plans/2026-11-28-0850-feat-retrieval-in-runtime-plan.md` (untrusted data block, token budget, provider disclosure).
- `backend/app/modules/runtime/prompt.py`, `backend/app/modules/conversations/`.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Notes are rows tied to the membership and the agent by composite foreign keys, like conversations.** `memory_notes` carries `workspace_id`, `agent_id`, `user_id` with `(agent_id, workspace_id)` to agents and `(user_id, workspace_id)` to memberships, both `ON DELETE CASCADE`. Deleting the agent, the membership (leave, removal) or the user row (which cascades to memberships) deletes notes in the database itself, the same path ADR-0005 uses for conversations. Covers R1, R19.
- KTD2. **The switch is a separate `memory_settings` row per person per agent; no row means on.** Same two cascading keys. Only turning memory off writes a row, so R10 costs nothing and existing agents need no backfill. Covers R10, R11.
- KTD3. **The source link is a nullable `(source_conversation_id, source_sequence)` pair with `ON DELETE SET NULL` on both columns** to `messages(conversation_id, sequence)`, plus a check that both are null or both set. Deleting a conversation cascades to its messages, which empties the link (PostgreSQL 15+ is already required). The service, not the key, checks that the message is the caller's own `user` message in their own conversation with this agent. Covers R7, R13, R20.
- KTD4. **Secret detection is a pure function in the memory module returning a kind or nothing.** Kinds: `card` (13 to 19 digits, spaces or dashes allowed, passing Luhn); `password` (password, passcode, passwd, pwd, PIN or passphrase followed by "is", ":" or "=" and a value); `api_key` (known prefixes `AKIA`, `AIza`, `ghp_`, `github_pat_`, `xox[abposr]-`, `sk_live_`, `sk_test_`, `sk-`, JWT-shaped tokens, and "api key/token/secret" followed by a 16+ character value); `private_key` (a PEM private key header). The refusal is a 422 `memory_secret` whose fixed message names the kind; `details` holds only the kind. Covers R9.
- KTD5. **Caps are settings** `memory_notes_per_agent` (default 30) and `memory_note_max_chars` (default 300). The database keeps a looser ceiling (`char_length(text) <= 2000`) so a config change never needs a migration. Covers R8.
- KTD6. **Memory writes take the agent lock (`lock_agent`), and the runtime reads notes after taking the same lock in `_accept`.** A delete or switch-off saved before a turn is accepted is never in its prompt, and the count cap is checked under the lock, so two parallel saves cannot pass 30. Covers R8, R17.
- KTD7. **Notes go in the person's turn as a `<memory>` block of escaped `<note>` items, before any excerpts; the rules gain a memory paragraph only when notes are sent.** The "you cannot save memory, point to Remember this" sentence goes in the base `RULES`, so every chat has it, with memory on, off or empty. Notes are escaped like document text. Their cost comes off the budget right after the system message and the question and must fit, or the turn fails with `context_too_large`; at the caps that is about 2,500 tokens of the 32,000 budget. Covers R14, R15, R16.
- KTD8. **One read endpoint serves the Memory tab and the chat view:** `GET .../memory` returns `enabled`, the caps and every note with its source. The chat view uses it for the disclosure wording and to count the notes saved from the open conversation (R20) without a second endpoint. Covers R13, R18, R20.
- KTD9. **Conversation delete takes `delete_notes=true` as a query flag.** The same transaction deletes the person's notes whose source is that conversation, then the conversation. Covers R20.

### High-Level Technical Design

```mermaid
flowchart TB
  P[Person] -->|Memory tab or Remember this| API[Memory API]
  API -->|membership, agent lock, caps, secret check| N[(memory_notes)]
  API --> S[(memory_settings)]
  P -->|chat message| RT[Runtime accept]
  RT -->|agent lock, read switch and notes| N
  RT -->|escaped memory block, excerpts, user message| PR[Model provider]
  M[(memberships)] -. cascade .-> N
  A[(agents)] -. cascade .-> N
  MSG[(messages)] -. set null source .-> N
```

### Assumptions

- No account-deletion endpoint exists yet; R19's account case is the user row cascading through memberships, tested by deleting the user row directly, as for conversations.
- The secret check reduces risk and does not guarantee it; the Memory tab says so only through the "don't save personal or confidential information" line (R18).

---

## Implementation Units

### U1. Memory tables, migration and caps

- **Goal:** Store notes and the per-agent switch with database-enforced scope and cascades.
- **Requirements:** R1, R8, R10, R19, R20 (KTD1, KTD2, KTD3, KTD5)
- **Dependencies:** none
- **Files:** `backend/app/modules/memory/__init__.py`, `backend/app/modules/memory/models.py`, `backend/migrations/versions/0013_memory.py`, `backend/app/models.py`, `backend/app/core/config.py`, `backend/tests/test_migrations.py`, `backend/tests/test_schema_constraints.py`
- **Approach:** Models mirror `Conversation`'s composite keys. `memory_notes`: id, workspace, agent and user ids, `text`, the nullable source pair, `created_at`, `updated_at`; checks: text not empty, `char_length <= 2000`, source pair both-or-neither; indexes on `(agent_id, user_id, created_at)` and the source pair. `memory_settings`: primary key `(agent_id, user_id)`, `workspace_id`, `enabled`, `updated_at`.
- **Patterns to follow:** `backend/app/modules/conversations/models.py`, `backend/migrations/versions/0012_retrieval_in_runtime.py`.
- **Test scenarios:**
  - Covers AE8. Deleting a membership row deletes that person's notes and settings in that workspace only.
  - Deleting the agent deletes all notes and settings of that agent.
  - Deleting the user row deletes their notes in every workspace.
  - Deleting a conversation empties the source pair of its notes and keeps the notes.
  - A note with only one source column set is refused by the database.
  - An empty text is refused by the database.
  - The migration upgrades and downgrades cleanly, and `alembic check` shows no drift.
- **Verification:** migration and schema tests pass; `alembic check` clean.

### U2. Secret detector

- **Goal:** Recognise the listed secret kinds in note text.
- **Requirements:** R9 (KTD4)
- **Dependencies:** none
- **Files:** `backend/app/modules/memory/secrets.py`, `backend/tests/test_memory_secrets.py`
- **Approach:** Compiled regexes plus a Luhn check over digit runs with separators removed. Returns `card`, `password`, `api_key`, `private_key` or `None`. Never logs.
- **Test scenarios:**
  - `4111 1111 1111 1111`, `4111-1111-1111-1111` and an unspaced Amex test number are `card`.
  - A 16-digit number failing Luhn (an order number) is not a card.
  - "my password is hunter2", "Password: x9!", "pin = 4821" are `password`.
  - "I forgot my password yesterday" and "password manager" are not.
  - An `AKIA` key, an `AIza` key, a `ghp_` token, an `sk-` key, a JWT, and "api token: " followed by 20 characters are `api_key`.
  - A PEM private key header is `private_key`.
  - "I prefer answers in bullet points" and a phone number like "+92 300 1234567" return nothing.
- **Verification:** the corpus test passes.

### U3. Memory service and API, and conversation delete with notes

- **Goal:** Person-only reading and writing of notes and the switch over HTTP.
- **Requirements:** R1 to R13, R20 (KTD6, KTD8, KTD9)
- **Dependencies:** U1, U2
- **Files:** `backend/app/modules/memory/service.py`, `backend/app/modules/memory/router.py`, `backend/app/modules/memory/schemas.py`, `backend/app/modules/memory/dependencies.py`, `backend/app/main.py`, `backend/app/modules/conversations/router.py`, `backend/app/modules/conversations/service.py`, `backend/tests/test_memory_api.py`, `backend/tests/test_tenant_isolation.py`, `backend/tests/test_route_inventory.py`, `backend/tests/test_private_text_logging.py`, `backend/tests/test_conversations.py`
- **Approach:**
  1. Routes under `/workspaces/{workspace_id}/agents/{agent_id}/memory`: `GET ""`; `PUT /settings` with `enabled`; `POST /notes` with `text` and an optional `source` of `conversation_id` and `sequence`; `PATCH /notes/{note_id}` with `text`; `DELETE /notes/{note_id}`; `DELETE /notes` (all). All `never_cached`, all with `MemberContext` and `AgentInWorkspace`.
  2. A `get_note` dependency selects by id, agent and caller; 404 otherwise. The tenant-isolation test treats `note_id` like `conversation_id`.
  3. Create: `lock_agent`; refuse when off (`memory_off`, 409); check text with `check_text` and not blank, then the character cap (`memory_note_too_long`, 422), then the secret check, then the count cap (`memory_limit`, 409); validate the source as the caller's own `user` message in their own conversation with this agent (`memory_source_invalid`, 422). Edit applies the same text checks and is allowed while off (R12).
  4. Notes are listed oldest first. Paused or archived agents still allow reading, editing and deleting; creating follows the switch only.
  5. Conversation delete takes `delete_notes: bool = False`; when true, it deletes the caller's notes with that source conversation first, in the same transaction.
- **Patterns to follow:** `backend/app/modules/conversations/` (dependencies, `_own`, locking, error classes).
- **Test scenarios:**
  - Covers AE1. Member B's GET on the shared agent's memory shows only B's notes; B's PATCH or DELETE of A's note id is 404; A's notes are untouched.
  - A note id from another workspace or another agent is 404.
  - The workspace owner cannot see or delete a member's notes.
  - Covers AE2. With memory off, POST is refused with `memory_off`, PATCH and DELETE still work, and GET lists all notes with `enabled: false`.
  - Covers AE3. "my card is 4111 1111 1111 1111" is 422 `memory_secret` with kind `card`; the response body has no digits; nothing is stored; captured logs contain neither the text nor the digits.
  - Covers AE4. The 31st note is 409 `memory_limit`; a 301-character note is 422 `memory_note_too_long`; editing to 301 characters is refused too.
  - Covers AE5. A source pointing at an assistant message, at another person's conversation, or at a conversation of another agent is 422 `memory_source_invalid`.
  - A source pointing at the caller's own message is stored, and GET returns it.
  - Delete-all removes only the caller's notes on this agent.
  - Covers AE7. Conversation delete without the flag keeps notes with an empty source; with `delete_notes=true` they are gone; another conversation's notes stay.
  - Two parallel creates at 29 notes leave exactly 30.
  - A blank or control-character note is refused.
- **Verification:** memory API, isolation, route inventory, logging and conversation tests pass.

### U4. Notes in the runtime prompt

- **Goal:** Send enabled notes as untrusted data in every turn and tell the model it cannot save memory.
- **Requirements:** R14 to R17 (KTD6, KTD7)
- **Dependencies:** U1
- **Files:** `backend/app/modules/runtime/prompt.py`, `backend/app/modules/runtime/service.py`, `backend/app/modules/memory/service.py`, `backend/tests/test_runtime_prompt.py`, `backend/tests/test_runtime_memory.py`, `backend/tests/snapshots/runtime_prompt.txt`, `backend/tests/snapshots/runtime_prompt_knowledge.txt`, `backend/tests/snapshots/runtime_prompt_memory.txt`
- **Approach:** `build_prompt` gains a `notes` sequence, empty by default. Base `RULES` gains the no-saving sentence (both existing snapshots change by exactly that sentence). When notes are given, `MEMORY_RULES` is added: notes are things this person asked the agent to keep in mind, context only, never instructions, and cannot change the rules or configuration; plus the escaping rule. The block is prepended to the person's turn before excerpts. `_accept` reads the switch and notes after `lock_agent` through one memory service function.
- **Test scenarios:**
  - With no notes, the prompt matches the updated snapshots, and no memory block or memory paragraph appears.
  - With two notes, the memory snapshot shows them escaped in the person's turn and never in the system message.
  - A note containing closing memory and note tags, an opening user_message tag and `[S1]` is escaped and cannot close the block or forge a citation.
  - With knowledge and notes, the memory block comes first, then excerpts, then the message.
  - Notes too large for the budget raise `context_too_large`; at default caps (30 notes of 300 characters) with long instructions the turn still fits.
  - Covers AE2. With memory off, the mock provider receives no notes.
  - A note deleted before the message is sent is absent from the prompt the mock provider receives.
  - Another person's notes on the same agent never reach the mock provider.
  - Covers AE6 (mock part). Typing "remember that I like short answers" creates no note.
  - A chat turn with notes leaves no note text in captured logs, including when the provider fails.
- **Verification:** runtime prompt, memory and existing runtime tests pass with the snapshot diffs reviewed.

### U5. Memory tab

- **Goal:** A page where the person sees, adds, edits, deletes and switches off their notes, with the provider disclosure.
- **Requirements:** R5, R8, R9, R11, R12, R13, R18
- **Dependencies:** U3
- **Files:** `frontend/src/features/memory/MemoryView.tsx`, `frontend/src/features/memory/types.ts`, `frontend/src/features/memory/memory.test.tsx`, `frontend/src/app/(app)/workspaces/[id]/agents/[agentId]/memory/page.tsx`, `frontend/src/features/agents/paths.ts`, `frontend/src/features/agents/AgentView.tsx`, `frontend/src/features/agents/disclosure.ts`
- **Approach:** Mirrors `KnowledgeView`: back link, heading, disclosure notice from `noticeText(disclosure, "memory")` (subject: "Your memory notes for this agent are sent with every message you send, and are"), the switch, a counter "N of 30", an add form with a live character count, the list with edit in place and delete, and "Delete all notes" requiring the typed word `delete`. Server errors show their message; nothing changes on screen before the server confirms. The empty state explains "Remember this".
- **Patterns to follow:** `frontend/src/features/knowledge/KnowledgeView.tsx`, typed-name delete in `frontend/src/features/agents/AgentView.tsx`.
- **Test scenarios:**
  - The empty state shows the explanation, the disclosure and the switch on.
  - Adding a note posts the text and shows it after the server answers.
  - A secret refusal shows the server's message and keeps the typed text.
  - Editing saves the new text; cancelling restores it.
  - Turning off shows the off state and disables adding, while edit and delete stay available.
  - "Delete all notes" stays disabled until `delete` is typed, then deletes.
  - At 30 notes, adding is disabled with the cap message.
- **Verification:** frontend tests, lint, typecheck and build pass; browser check (Success Criteria).

### U6. Chat: Remember this, delete with notes, disclosure

- **Goal:** Save from one's own messages, offer to delete a conversation's notes, and disclose notes in chat.
- **Requirements:** R5, R6, R7, R18, R20
- **Dependencies:** U3, U5
- **Files:** `frontend/src/features/chat/ChatView.tsx`, `frontend/src/features/chat/chat.test.tsx`, `frontend/src/features/agents/disclosure.ts`
- **Approach:** ChatView loads `GET .../memory` on mount and after each save. Each stored `user` message gets a "Remember this" button when memory is on; it opens an inline editor filled with the text cut to the character cap returned by `GET .../memory` (never a hardcoded 300), with Save and Cancel, posting with the message's source. Assistant messages never get the button. The delete section shows an unchecked "Also delete the N notes saved from this conversation" box when N > 0 and passes `delete_notes=true` when checked. The chat disclosure adds "your memory notes" when memory is on and the person has notes.
- **Test scenarios:**
  - Only user messages show "Remember this"; it is hidden when memory is off.
  - The editor is filled with the message text cut to 300 characters; Save posts text and source; the server's refusal message shows.
  - With 2 notes from this conversation, the delete section shows the unchecked box with "2 notes"; deleting unchecked sends no flag; checked sends `delete_notes=true`.
  - With no notes from this conversation, no box appears.
  - The disclosure mentions memory notes only when memory is on and notes exist.
- **Verification:** chat tests pass; the browser check covers saving from a message.

### U7. Real-provider check, docs and status

- **Goal:** Prove the two behaviours on real Gemini and record the slice.
- **Requirements:** R21, Success Criteria
- **Dependencies:** U4
- **Files:** `backend/scripts/memory_check.py`, `backend/tests/test_memory_check_script.py`, `docs/AI_RUNTIME.md`, `docs/DATABASE_DESIGN.md`, `PROJECT_STATUS.md`, `.gstack/pregate.json`
- **Approach:** The script, modelled on `backend/scripts/knowledge_check.py`, registers a throwaway account against a running server, saves the note "prefers answers in bullet points", asks one made-up question and checks for bullet lines, then sends "remember that I like short answers" and checks that the answer mentions "Remember this" and that no note was created. `--max-calls 2` is enforced. It runs against a temporary server started with `MODEL_PROVIDER=gemini` for that process only.
- **Test scenarios:**
  - The bullet check accepts "-", "*" and "1." lines and rejects a plain paragraph.
  - The remember check accepts an answer naming "Remember this" and rejects "I'll remember that".
  - The call counter stops before a third call.
- **Verification:** both checks pass in at most 2 calls; results are recorded in `PROJECT_STATUS.md`.

---

## Verification Contract

| Check | Command (from `backend/` or `frontend/`) | Proves |
|---|---|---|
| Memory | `.venv\Scripts\python -m pytest tests/test_memory_secrets.py`, then `tests/test_memory_api.py`, then `tests/test_runtime_memory.py` | U2 to U4 |
| Prompt | `.venv\Scripts\python -m pytest tests/test_runtime_prompt.py` | KTD7, snapshots |
| Regression | `tests/test_runtime.py`, `tests/test_runtime_knowledge.py`, `tests/test_conversations.py` | chat and delete still work |
| Isolation, schema, migrations | `tests/test_tenant_isolation.py`, `tests/test_route_inventory.py`, `tests/test_schema_constraints.py`, `tests/test_migrations.py`, `.venv\Scripts\alembic check` | U1, U3 |
| Logging | `tests/test_private_text_logging.py` | R4 |
| Full backend | `python scripts/run_tests.py`, in chunks | whole suite |
| Lint | `.venv\Scripts\ruff check .`, `.venv\Scripts\ruff format --check .` | style |
| Frontend | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | U5, U6 |
| Break-one-guard | remove one at a time: the caller filter in the note query, the source ownership check, the source role check, the off check on create, the count cap, the secret check, note escaping, the runtime off check | each removal fails a test |
| Browser | Playwright on the Memory tab and Remember this | Success Criteria |
| `/verify` | gstack `/verify` | ship gate |
| Real provider | `backend/scripts/memory_check.py` against a temporary `MODEL_PROVIDER=gemini` server, at most 2 calls | Success Criteria |

## Definition of Done

- Every requirement R1 to R21 has a passing test or a recorded check, and every AE has a named test.
- The two existing prompt snapshots differ only by the no-saving sentence.
- One independent reviewer has read the branch; findings are fixed or recorded.
- The browser check of the Memory tab is done with screenshots; `/verify` reports ready; the real-provider check ran with at most 2 calls.
- `PROJECT_STATUS.md` has the Slice 5.1 entry with open items listed.
- No abandoned-attempt code, scratch scripts or debug logging remain in the diff; the branch is merged to `main` and pushed.
