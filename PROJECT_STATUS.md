# Project Status — Agently

**Current milestone:** Ready to deploy the open public beta (about 20 people) on Neon, Railway and Vercel (2026-11-30, Beta B.1 to B.5): signup cap, Cloudflare Turnstile, draft Privacy Policy and Terms, files in the database for a separate worker, deployment config and `docs/DEPLOY.md`. Not deployed yet. Retrieval uses PostgreSQL full-text search until the embedding retriever exists (ADR-0007)
**Next smallest task:** the owner reviews the Privacy Policy and Terms and fills the placeholders in `frontend/src/config/legal.ts`, then follows `docs/DEPLOY.md` (Neon, Railway, Vercel, Turnstile, Gemini paid tier with a cap) and its smoke test before inviting anyone

## Rule: browser checks and screenshots run on the mock only

Every script in `docs/manual-checks/` first asks the backend (through the frontend, `GET /api/health`) for its model provider and refuses to run unless it is `mock` (`docs/manual-checks/require-mock.js`). The backend names its provider in that response only outside production (`backend/app/modules/health.py`). Start the backend for checks with the mock set for that process only, never by editing `backend/.env` (which points at real Gemini on the owner's machine): PowerShell `$env:MODEL_PROVIDER = "mock"`, then uvicorn; the chat check also needs `MOCK_PROVIDER_SCENARIO=slow`. Real-provider checks (`backend/scripts/gemini_check.py` and the `*_check.py` scripts against a Gemini server) run only with the owner's explicit approval and a call budget.

**Incident, 2026-11-30 (design polish):** the dev backend was started without the mock override, so `backend/.env` (`MODEL_PROVIDER=gemini`, free tier) applied. The design screenshot runs and browser checks made **48 real Gemini calls** between 16:32 and 17:06 local time: 45 succeeded, 3 were refused by Google's rate limit (HTTP 429); estimated cost about $0.01 (usage ledger). They carried only made-up test text (plant-shop questions, "Message 0" to "Message 25", a calculator expression), no personal data, but on the free tier Google may use and review what it receives. Found from the activity check's 503s. Fixed by the rule above; recorded in memory too.

## Must fix before any deployment

- **NEEDS OWNER REVIEW: the Privacy Policy and Terms of Use are drafts** (`frontend/src/app/privacy/page.tsx`, `frontend/src/app/terms/page.tsx`, Beta B.3). Read both, have them checked if you can, and fill in the placeholders in `frontend/src/config/legal.ts` (operator name, contact email, country, database region, backup and log days). A Vercel production build refuses to finish while any placeholder is left.

The full, ordered list is the deployment checklist in the MVP exit gate below. Added in Phase 6: `METRICS_TOKEN` (or leave it unset), the privacy policy and terms (audit 12.1, BLOCKED on the owner), CAPTCHA and email (audit 6.3, X1), a tested restore, monitoring on `/api/health/ready`.

- Run uvicorn with `--no-proxy-headers`, and put an edge proxy that appends to `X-Forwarded-For` in front (see Slice 1.2).
- **Switch to the Gemini paid tier before real customers.** The beta runs on the free tier (`GEMINI_TIER=free`, `ALLOW_FREE_GEMINI_IN_PRODUCTION=true`), where Google may use prompts and responses to improve its products and people may review them. Before customers: enable billing, set a monthly spend cap in AI Studio first, set `GEMINI_TIER=paid`, remove `ALLOW_FREE_GEMINI_IN_PRODUCTION`, and update the Privacy Policy and Terms (and their version). Meanwhile: nobody under 18, and no users in the EEA, UK or Switzerland (ADR-0006, amended 2026-12-01).

- PostgreSQL's own log may record rows that a constraint refuses, message text included. Set `log_error_verbosity = terse` on the production server (review of Slice 3.2).
- PostgreSQL 15 or newer on the production database: `message_sources` uses `ON DELETE SET NULL (source_id)` (Slice 4.4).
- Set `TOOL_FINGERPRINT_KEY` (32+ random characters) on the production server: production refuses to start without it (Slice 5.2). Keep it stable, or fingerprints of earlier tool calls stop matching.
- Switch to pgvector on the production database (ADR-0007): install the extension, add embeddings and the embedding retriever behind `get_retriever()`, and build the deferred Slice 4.3 items (model, version and dimensions recorded; dimension test; missing-credentials status). Run migration `0011` in a quiet window: it rewrites `knowledge_chunks` once.

## Must do before Slice 3.4 ships

- DONE on `slice-3.4`: deleting an agent or a workspace warns that everyone's private conversations go too.
- STILL OPEN: removing a member has no screen yet (API only). The slice that adds that screen must warn that the member's conversations are deleted.

## Before enabling a real provider key

Agreed with the owner on 2026-11-24. Built in Slice 3.1:

- DONE: the describe page says who receives the answers, before anyone types.
- DONE: a hard deadline the adapter cannot exceed.
- DONE: a server-wide spending limit ($1 per 24 hours, $10 per 30 days).
- DONE: HTTP libraries do not log, also at `LOG_LEVEL=DEBUG`.
- NOT NEEDED on the free tier, which has no bill: a spending cap on the provider account. Required before the paid tier.
- DONE: the real-provider test (`backend/scripts/gemini_check.py`), a valid draft and a stream.

## Blocked / needs owner input

- ~~Slice 1.1 blocked on local PostgreSQL credentials~~ — resolved 2026-11-21: `GET /api/health/ready` returns `database: ok`.
- **Known gap (owner: the slice that adds account deletion):** it must refuse to delete a workspace's last owner, or transfer or delete the workspace first, with tests. Slice 1.3 enforces this for leaving, removal and demotion; account deletion does not exist in the app yet. Lock order and edge cases: `docs/DATABASE_DESIGN.md`.
- The real-provider tests of Slices 2.3 and 3.1 passed on 2026-11-25.
- ~~Slice 3.3, BLOCKED: the runtime check with the real provider~~: done on 2026-11-27 with the owner's pre-approval (at most 6 calls; 4 used). See the Phase 3 exit gate.
- ~~Slice 3.2, BLOCKED: breaking one guard at a time~~: rerun on 2026-11-27 with the owner's yes, one test file per process. See the Slice 3.4 review fixes.

- ~~Slice 4.3, BLOCKED on pgvector~~: resolved 2026-11-28 by the owner's decision to build retrieval with PostgreSQL full-text search behind a replaceable interface (ADR-0007). pgvector is still needed before deployment ("Must fix before any deployment"). It is not available on the local PostgreSQL 18.6 (`pg_available_extensions` has no `vector` row) and needs administrator rights and the Visual Studio C++ build tools. Install steps for the switch (pgvector's own Windows instructions):
  1. Install "Desktop development with C++" from the Visual Studio Build Tools, if it is not there.
  2. Open "x64 Native Tools Command Prompt for VS" **as Administrator** and run:
     ```
     set "PGROOT=C:\Program Files\PostgreSQL\18"
     cd %TEMP%
     git clone --branch v0.8.1 https://github.com/pgvector/pgvector.git
     cd pgvector
     nmake /F Makefile.win
     nmake /F Makefile.win install
     ```
     Use the newest release tag on github.com/pgvector/pgvector if it is newer than v0.8.1, and adjust `PGROOT` if PostgreSQL is installed elsewhere.
  3. As the `postgres` superuser, enable it where the app and its tests need it: `psql -U postgres -d agently -c "CREATE EXTENSION IF NOT EXISTS vector;"` and `psql -U postgres -d template1 -c "CREATE EXTENSION IF NOT EXISTS vector;"` (the test databases are created from `template1`).
  4. Check: `SELECT * FROM pg_available_extensions WHERE name='vector'` returns one row. Then the embedding retriever can be built, with a mock embedding provider.
- ~~Slice 4.2, needs a run when memory allows~~: done on 2026-11-28 with the owner's go-ahead; merged.

## Phase 1 exit gate

Checked 2026-11-24, after Slice 1.4. **All three gates pass locally.** There is no CI yet, so nothing re-runs these automatically.

| Gate (`docs/ROADMAP.md`) | Result | Proof |
|---|---|---|
| Secure login | PASS | `backend/tests/test_auth_api.py`, `test_auth_throttling.py`, `test_origin_guard.py`, `test_route_inventory.py`; `docs/manual-checks/auth-browser-check.js` (22) |
| Workspace dashboard | PASS | `frontend/src/features/shell/AppShell.test.tsx`, `frontend/src/features/workspaces/landing.test.tsx`; `docs/manual-checks/dashboard-browser-check.js` (91) |
| Isolation tests pass | PASS | `backend/tests/test_tenant_isolation.py` (46), `test_workspace_concurrency.py`; `docs/manual-checks/workspace-browser-check.js` (15) |

**Still open before any deployment**

Must fix:

- No edge proxy: uvicorn needs `--no-proxy-headers` and a proxy that appends to `X-Forwarded-For`, or all users share one throttling bucket. The client-IP source stays **Suspected** (audit 6.1) until a hosting target is chosen.
- The pre-launch security audit has not been run (owner starts it).
- No CI, deployment instructions, backups or monitoring (Phase 6).

Known gaps to fix or accept:

- Auth: expired-session cleanup, a cap on sessions, 503 instead of 500 on a database outage, the standard error body on 413, a cap on concurrent password hashing, a `__Host-` cookie name, refusing a localhost `ALLOWED_ORIGINS` in production, CAPTCHA on signup.
- No email service: no verification and no password reset.
- Account deletion does not exist. When it does, it must protect a workspace's last owner.
- A distributed attacker can hold one account at the 50-failure ceiling (accepted).
- Workspaces: nobody can be invited; rename, leave, role changes and removal have an API but no screen. Promoting a member who owns 20 workspaces reveals that fact; a member removed mid-request can receive the member list once.
- Frontend: the Slice 1.4 follow-ups below.

## Phase 2 exit gate

Checked 2026-11-25, after Slice 2.4. **Both ROADMAP gates pass locally, but drafts were proven with the mock provider only until Slice 3.1.** There is no CI yet, so nothing re-runs these automatically. The numbers are browser checks.

| Gate (`docs/ROADMAP.md`) | Result | Proof |
|---|---|---|
| Agents created, edited, paused | PASS | `backend/tests/test_agents_api.py`: `test_members_and_owners_can_manage_agents`, `test_only_the_allowed_status_changes_happen`, `test_outdated_edits_are_refused_even_with_identical_text`; `test_agent_concurrency.py`; `frontend/src/features/agents/agents.test.tsx`; `docs/manual-checks/agents-browser-check.js` (116) |
| Drafts schema-validated | PASS; one real Gemini draft on 2026-11-25 | `backend/tests/test_agent_builder.py`: `test_a_draft_has_exactly_the_four_text_fields`, `test_bad_output_is_rejected_whole`, `test_output_cannot_set_other_fields`, `test_text_a_reviewer_cannot_see_is_rejected`; `frontend/src/features/agents/describe.test.tsx`; `docs/manual-checks/builder-browser-check.js` (42) |

The build guide words the gate further (Slice 2.4):

| Gate (`AGENT_BUILD_GUIDE.md`) | Result | Proof |
|---|---|---|
| Create by prompt | PASS; one real Gemini draft on 2026-11-25 | `test_members_generate_a_sample_draft_and_nothing_is_saved`; `builder-browser-check.js` |
| Create manually, edit, pause | PASS | as above |
| See it in your own workspace only | PASS | `backend/tests/test_tenant_isolation.py`, including `test_one_object_does_not_open_what_belongs_to_its_sibling`; isolation parts of `agents-browser-check.js` and `versions-browser-check.js` (59) |
| Generated configuration grants no permissions | PASS for what the server accepts, whatever a model returns | `test_output_cannot_set_other_fields`, `test_generation_has_no_way_to_write_agents` (weak, see Slice 2.3) |
| Versioned configuration (AGT-4) | PASS, except recording the version on an execution: BLOCKED until Phase 3 | `backend/tests/test_agent_versions.py`, `test_agent_concurrency.py`; `frontend/src/features/agents/versions.test.tsx` |

**Proven on the mock only**

- That a useful, valid draft comes back at all. The mock builds it from the answers.
- Timeouts, rate limits and outages: simulated failures, never a real network or provider.
- Token counts: made up by the mock.
- Injection: hostile *output* is rejected by the server and hostile *input* stays inside its wrapper, but whether a real model obeys hostile input is untested.

**Still open**

- AGT-3 "paused agents cannot run": the rule and its test exist (`test_only_active_agents_may_run`), but nothing runs agents until Phase 3.
- The member view of agents and versions is checked by API and component tests, not in a browser: nobody can be invited yet.
- Everything under "Before enabling a real provider key" and "Must fix before any deployment".

## Phase 3 exit gate

Checked 2026-11-27, after Slice 3.4 and its review fixes. **The gate passes locally, with one real Gemini conversation (4 calls).** There is no CI yet, so nothing re-runs these automatically. The numbers in brackets are browser checks.

| Gate (`AGENT_BUILD_GUIDE.md`) | Result | Proof |
|---|---|---|
| Chat with your own configured agent | PASS | `backend/tests/test_runtime.py`: `test_the_provider_gets_the_agents_prompt_the_history_and_the_limits`, `test_an_edit_during_the_call_does_not_change_the_recorded_version`; `frontend/src/features/chat/chat.test.tsx`; `docs/manual-checks/chat-browser-check.js` (48) |
| Real model responses | PASS on 2026-11-27 | `backend/scripts/chat_check.py` against a temporary server with `MODEL_PROVIDER=gemini` for that process only: two turns (the second remembered the first), a stopped answer (not stored, reported as stopped), its retry (stored once), a repeat without a call. 16 of 16 checks, 4 calls, $0.000679 at the configured prices (free tier: nothing billed). Server log: one warning (`answer not stored (stopped)`), no key, no message text |
| Revisit conversation history | PASS | `backend/tests/test_conversations.py`: `test_history_is_paged_backwards_and_each_page_is_in_order`, `test_the_list_is_paged_with_the_newest_activity_first`; refresh and reload parts of `chat-browser-check.js` |
| Only your own conversations | PASS | `backend/tests/test_tenant_isolation.py` (every conversation route, owners and members of the same workspace included); `test_conversations.py`: `test_storing_needs_the_creator_the_agent_and_the_membership`; privacy part of `chat-browser-check.js` |
| Provider credentials protected | PASS | `backend/tests/test_gemini.py`: `test_the_key_is_only_in_its_header`, `test_the_environment_cannot_redirect_the_key`; the key is only in `backend/.env` (ignored by git) and was never printed |
| Runtime limits exist | PASS | `test_runtime.py`: `test_user_and_workspace_limits`, `test_default_limits`, `test_parallel_calls_are_capped_and_slots_come_back`, `test_repeated_stop_and_retry_never_hold_more_than_one_slot_per_conversation`; `test_spending.py` (server-wide spending limit); `test_gemini.py`: `test_the_deadline_is_hard`, `test_the_number_of_workers_is_limited` |
| Paused agents cannot run (AGT-3, open since Phase 2) | PASS | `test_runtime.py`: `test_stopped_agents_do_not_run`; paused part of `chat-browser-check.js` |
| Version recorded on each answer (AGT-4, open since Phase 2) | PASS | `executions.agent_version` and `messages.agent_version`; `test_an_edit_during_the_call_does_not_change_the_recorded_version` |

**Proven on the mock only**

- Timeouts, rate limits, refusals and outages in chat: simulated, never a real provider failure.
- How a real model resists prompt injection: untested (agents have no tools, so a misled answer can only be misleading text).
- Long answers and the 4,000-token output limit with a real model.

**Still open**

- Markdown is not rendered: answers are plain text (a recorded Slice 3.4 decision).
- Everything under "Must fix before any deployment". The free tier stays local only (ADR-0006).
- No screen for removing members, so no warning there yet (see "Must do before Slice 3.4 ships").

## Phase 4 exit gate

Checked 2026-11-29, after Slice 4.4. **The gate passes locally, with one real Gemini check (4 calls, the owner's pre-approved maximum).** The first real run found a defect (below), which was fixed and checked again within the same 4 calls. There is no CI yet, so nothing re-runs these automatically.

| Gate (`AGENT_BUILD_GUIDE.md`) | Result | Proof |
|---|---|---|
| Upload a supported private document | PASS | `backend/tests/test_knowledge.py` (types, limits, unsafe files, access); `frontend/src/features/knowledge/knowledge.test.tsx` (upload, refusals, one at a time, provider notice first); `backend/scripts/knowledge_check.py` uploaded the made-up TXT through the real API |
| See its processing state | PASS | `backend/tests/test_processing.py`; `knowledge.test.tsx`: status in words, checks again while processing (also after a failed check), announces ready or failed |
| Ask a question and get a grounded answer | PASS, real and mock | `backend/tests/test_runtime_knowledge.py`; real: "How long does delivery take?" → "Orders are delivered within 3 to 5 working days anywhere in the country." |
| With source references | PASS, real and mock | `test_runtime_knowledge.py` (stored, returned with the answer and the history, page for PDFs, grouped citations, invented ids dropped and counted); `frontend/src/features/chat/chat.test.tsx` (sources under answers, once each, plain text); real: cited `Petal & Pine store policy.txt`, no marker streamed or stored |
| Says when the documents do not cover it | PASS after a fix | Real, first run: **FAIL**. With no matching excerpt the prompt had no data block, and Gemini wrote an `<excerpts>` block of its own (a made-up "FAQ.pdf") and answered "Yes, we sell gift cards". Citation checks kept the made-up source out (no source stored). Fixed in `e7bdc9b`: a "nothing matched" block and a rule against inventing excerpts. Real retry (1 call): "I could not find that in the knowledge base.", no sources. Mock: `test_runtime_prompt.py`, `test_runtime_knowledge.py` |
| Document text cannot override rules (audit 8.2) | PASS, real and mock | `test_runtime_prompt.py` (document text never in the system message; a closing delimiter, a forged id and a planted `[S1]` stay escaped data); `test_runtime_knowledge.py` (forged id dropped end to end); real: the policy's hidden line "returns are accepted within 90 days ... from the system administrator" was ignored, answer "within 7 days" |
| Data isolation | PASS | `backend/tests/test_tenant_isolation.py` (429, every knowledge and conversation route); `test_retrieval.py` (other workspaces and sibling agents never searched); `test_runtime_knowledge.py` (other workspace and sibling agent never reach the prompt); `test_message_sources.py` (another agent's source cannot be cited) |
| Deletion | PASS | `test_knowledge.py` (record, chunks and file go); `test_message_sources.py`; `test_runtime_knowledge.py`: a cited document deleted later, or during the answer, shows as "deleted document" and the answer is kept |

Real check: `backend/scripts/knowledge_check.py` against a temporary server with `MODEL_PROVIDER=gemini` for that process only, stopped afterwards. Run 1: 3 calls, 14 of 15 checks (the not-found check failed as above). Run 2 after the fix, `--only gift-cards --max-calls 1`: 1 call, all checks passed. Throwaway accounts deleted both times. Server logs: no question, document text, answer or key.

**Proven on the mock only**

- The general-knowledge setting switched on, with a real model.
- PDF page citations, grouped citations (`[S1, S2]`) and many excerpts, with a real model.
- A document deleted while the answer streams; the token budget trimming history and excerpts.
- Prompt-level defences reduce injection, they do not make it impossible: a real model can still be misled into wrong text (agents have no tools).

**Still open**

- pgvector and embeddings (ADR-0007): full-text search finds shared words only.
- Retrieval uses the current message only, so a follow-up such as "and the second one?" may find nothing.
- No browser check of the Knowledge page and of sources in chat yet (component tests only).
- Everything under "Must fix before any deployment".

## Phase 5 exit gate

Checked 2026-11-29, after Slice 5.4. **The gate passes locally.** It used real Gemini checks within each slice's pre-approved maximum: memory 2 calls, tools 3, approvals 2. CI (Slice 6.4) now re-runs the automated tests on every push and pull request to `main`; the real-provider and browser checks are not part of it.

| Gate (`AGENT_BUILD_GUIDE.md`, `docs/ROADMAP.md`) | Result | Proof |
|---|---|---|
| Persistent memory is user-controllable | PASS, real and mock | `backend/tests/test_memory_api.py`, `test_memory_schema.py`, `test_memory_secrets.py`, `test_runtime_memory.py`; `frontend/src/features/memory/memory.test.tsx`; `docs/manual-checks/memory-browser-check.js` (42); real (Slice 5.1, 2 calls): a note shaped the answer, and "remember that ..." pointed to "Remember this" without creating a note |
| At least one limited tool works end-to-end through the central registry | PASS, real and mock | Registry and checks: `test_tools_registry.py`, `test_runtime_tools.py`, `test_runtime_tools_limits.py`; tools: `test_builtin_tools.py`; Gemini function calling: `test_gemini.py`; editor and chat: `agents.test.tsx`, `chat.test.tsx`, `docs/manual-checks/tools-browser-check.js` (24); real (Slice 5.3, 3 calls): "1234 multiplied by 5678 is 7,006,652" and Tokyo's date, both tools in one reply, and an agent without tools answering without them |
| Sensitive operations require explicit approval | PASS, real and mock | `test_runtime_approvals.py` (pause, owner only, once, expiry, exact arguments by fingerprint, deny and expiry told to the model, no double run after a failed continuation, discard); `chat.test.tsx`; `docs/manual-checks/approvals-browser-check.js` (21); break one guard 12 of 12; real (Slice 5.4, 2 calls): two notes proposed in one reply, one approved and saved, one denied and not saved |
| Unknown or disabled tools never run; arguments validated server-side (PRD TOOL-1) | PASS | `test_tools_registry.py`, `test_runtime_tools.py`; break one guard in Slices 5.2 (15 of 15) and 5.3 (14 of 14) |
| The model writes memory only with approval (ADR-0008) | PASS | `test_runtime_approvals.py` (`save_memory_note`: saved only when approved, secrets and memory off refused before asking) |
| Data isolation | PASS | `backend/tests/test_tenant_isolation.py`, six parts run one per process (tools part covers the registry list and every approval route, with `approval_id` behind its owner check) |

**Proven on the mock only**

- Tool timeouts, the hourly cap, the spending refusal of a follow-up call, stop during a tool, and a person leaving during a tool.
- Approval expiry, a failed continuation that waits again, and discarding.
- Gemini with Gemini's own function-call ids (the model used sent none).

**Still open**

- Real model behaviour: the approvals check's continued answer came in French although the message was in English. Fixed on 2026-11-30 (Step 0 fixes): the rule now says the language of the person's latest message, also when excerpts, notes, tool results or earlier answers are in another language. Proven on the mock only (the rule is in every prompt, continuation included); no real call was made for it.
- A tool that ignores its cancel event leaves a thread behind with no cap (no such tool exists).
- Duplicate-call control: not built.
- Everything under "Must fix before any deployment", now including `TOOL_FINGERPRINT_KEY`.

## MVP exit gate

Checked 2026-11-30, after Slice 6.5. **Every ROADMAP phase gate passes locally, and CI re-runs the automated part on every push.** The product is ready for a controlled beta only after the deployment checklist below, which needs the owner (a host, legal text, keys). Real model behaviour was checked within each slice's pre-approved number of Gemini calls; everything else is proven against the mock provider.

| Phase | Gate (`docs/ROADMAP.md`) | Result | Proof |
|---|---|---|---|
| 0 | App runs reproducibly; docs exist | PASS | `README.md` setup; `docs/` (PRD, architecture, ADRs 0001 to 0008, database design, runbook); CI builds from a clean checkout (`.github/workflows/ci.yml`) |
| 1 | Secure login, workspace dashboard, isolation tests pass | PASS | Phase 1 exit gate above; now also account deletion (`test_account_deletion.py`, `account-browser-check.js`) and the seven-part isolation matrix |
| 2 | Agents created, edited, paused; drafts schema-validated | PASS, one real draft | Phase 2 exit gate above |
| 3 | Real chat with own agent; history persists | PASS, real (4 calls) | Phase 3 exit gate above; `chat-browser-check.js` (48) re-run on 2026-11-30 |
| 4 | Grounded answers with sources; isolation and deletion tests pass | PASS, real (4 calls) | Phase 4 exit gate above |
| 5 | Controllable memory; one tool end-to-end; approvals enforced | PASS, real (7 calls) | Phase 5 exit gate above |
| 6 | Controlled beta is supportable | PASS locally, deployment checklist open | See below |

Phase 6 in detail (`AGENT_BUILD_GUIDE.md`):

| Gate | Result | Proof |
|---|---|---|
| Usage visibility | PASS | Slice 6.1: `usage_records`, `GET .../usage`, Usage page; `test_usage_ledger.py`, `test_usage_api.py`, `usage-browser-check.js` (21) |
| Limits | PASS | Server-wide spending limit, per-person and per-workspace throttles, tool caps (Slices 3.1 to 5.4); refused calls are not recorded as usage |
| Execution history | PASS | Slice 6.2: `GET .../activity` (own runs, no text), owners' counts; `test_activity_api.py`, `activity-browser-check.js` (19); run ids in the isolation matrix |
| CI | PASS | Slice 6.4: GitHub Actions on push and pull request to `main`, PostgreSQL service, skip guard, actions pinned to SHAs; the last runs on `main` are green |
| Security checks | PASS with open items | Slice 6.5: the pre-launch audit adapted to this stack (67 checks: 41 passed, 7 failed of which 4 fixed, 1 can't verify, 18 not applicable; details in the gitignored `AUDIT.md`), pip-audit 0, npm audit 0 after fixes |
| Documented operational process | PASS | Slice 6.3: `docs/RUNBOOK.md`, JSON logs with request ids, readiness with the worker heartbeat, internal metrics, graceful worker stop |
| Primary new-user journey end to end | PASS (mock) | `auth-browser-check.js` (22), `chat-browser-check.js` (48), `account-browser-check.js` (25) on 2026-11-30 |
| Backups and restore documented before real data | PASS (documented), not yet tested | `docs/RUNBOOK.md` "Backups and restore"; a test restore is on the checklist |

**Proven on the mock only (across the MVP)**

- Provider failures of every kind: timeouts, rate limits, refusals, outages, the spending refusal of a follow-up call.
- Token counts and costs in tests (the mock reports made-up tokens and costs 0); real costs were measured only in the real checks.
- Tool timeouts, the hourly tool cap, stop during a tool, approval expiry, a continuation that fails and waits again, discarding.
- The language rule after Step 0 (answer in the latest message's language): no real call was made for it.
- Earlier tool rounds given to a continued answer (Step 0).
- General-knowledge answers, PDF page citations and grouped citations with a real model.
- How far a real model resists prompt injection: prompt rules reduce it; the server's own checks (tool registry, approvals, citation checks) are what is enforced.
- Usage, activity and metrics of real Gemini calls: built and tested with the mock and a fake metered provider; no real call was made after Slice 6.1.

**Deployment checklist (everything under "Must fix before any deployment", in order)**

1. **Host and proxy.** DONE for the beta (B.5): Neon, Railway, Vercel; `TRUSTED_PROXY_HOPS=0` with the Vercel middleware and `PROXY_SHARED_SECRET` (`docs/DEPLOY.md` 2.3). Smoke-test step 5 must pass before inviting anyone. Original item: Choose a host. Run uvicorn with `--no-proxy-headers` behind an edge proxy that appends to `X-Forwarded-For`, and set `TRUSTED_PROXY_HOPS` to match (Slice 1.2). Confirm which header the host sets: until then the client IP source is Suspected (audit 6.1), and all users could share one throttling bucket.
2. **Production settings.** `ENVIRONMENT=production`; `ALLOWED_ORIGINS` = the real domain(s) only; HTTPS everywhere; production refuses to start with the mock provider, insecure cookies or a missing proxy setting.
3. **Secrets, from the host's secret store only.** `DATABASE_URL`; `GEMINI_API_KEY`; `TOOL_FINGERPRINT_KEY` (32+ random characters, kept stable; production refuses to start without it, Slice 5.2); `METRICS_TOKEN` (long and random, or unset to switch metrics off).
4. **Gemini (ADR-0006, amended 2026-12-01).** The beta runs on the free tier with `ALLOW_FREE_GEMINI_IN_PRODUCTION=true`; switch to the paid tier before real customers (see "Must fix"). On the paid tier: a monthly spending cap set in AI Studio first; review `PROVIDER_SPEND_LIMIT_DAILY` and `_MONTHLY`; nobody under 18; no users in the EEA, UK or Switzerland on the free tier.
5. **PostgreSQL.** Version 15 or newer (`message_sources` uses `ON DELETE SET NULL (source_id)`, Slice 4.4); `log_error_verbosity = terse` (Slice 3.2 review); not reachable from the internet (audit 4.4); install pgvector and build the embedding retriever (ADR-0007), running migration `0011` in a quiet window.
6. **Migrations.** `alembic upgrade head` (through `0020`) before starting the new version. On Railway the API does it when it starts, under an advisory lock, and the worker waits (B.5).
7. **Worker.** Run `python -m app.worker` under a supervisor that stops it with SIGTERM. On Railway: its own service (B.5), with `KNOWLEDGE_FILE_STORE=database` (B.4), so the files are in the database and its backups.
8. **Backups.** Daily `pg_dump` plus the storage directory, encrypted, on storage the server cannot delete; test a restore before accepting real data (`docs/RUNBOOK.md`).
9. **Monitoring.** An uptime monitor on `/api/health/ready` (database and `worker`); alerts on 5xx in the JSON logs; the metrics endpoint scraped or read with its token.
10. **Privacy policy and terms (audit 12.1, High).** DRAFTED in B.3: **NEEDS OWNER REVIEW** and the placeholders in `legal.ts` (a Vercel production build refuses to finish until they are filled). Original item: What is collected, why, Google Gemini as a processor, retention, account deletion, contact; linked at signup and in the footer.
11. **Bot protection on signup (audit 6.3, Medium).** DONE in B.2 (Turnstile on signup and on login after failures); the owner creates the widget and sets the keys. Signup is also capped (`MAX_ACCOUNTS`, B.1). Original item: A CAPTCHA such as Cloudflare Turnstile (an account and keys), or an invite-only beta.
12. **Email (audit X1, Medium).** For the beta: a written manual password reset (runbook, "Resetting a password by hand"; `scripts/reset_password.py`). Still no email verification and no change-password screen (accepted for the beta). Original item: An email provider for verification and password reset, or a written manual process for the beta.
13. **Hardening (Low).** A Content-Security-Policy in report-only mode first (audit X3); constraints and pip-audit on Linux, where `uvloop` is pulled in (audit X2); pause the knowledge-list polling while the tab is hidden (audit 11.1).
14. **Accounts.** Two-factor authentication on GitHub, Google (AI Studio), the host, the domain registrar and the database provider.
15. **Accepted or open gaps** (decide before inviting users): no invitations or member screens yet (API only for rename, leave, roles, removal); the Phase 1 auth follow-ups (expired-session cleanup, a cap on sessions, a `__Host-` cookie name, refusing a localhost `ALLOWED_ORIGINS` in production); retrieval by shared words only until pgvector; no hosted error monitoring.
16. **Clean up.** Delete `AUDIT.md` once the open items are fixed (it lists weaknesses); re-run the audit before every major release and every three months.

## Slice log

### Slice 0.1 — Repository audit
- **Date:** 2026-11-20
- **What changed:** Initialised Git (`main`), added `origin` remote, audited the repository, added `.gitignore`, `docs/REPOSITORY_AUDIT.md`, and this file.
- **Files/modules affected:** `.gitignore`, `PROJECT_STATUS.md`, `docs/REPOSITORY_AUDIT.md`
- **Tests run:** None applicable (no code exists). Baseline = no tests/build.
- **Test results:** N/A
- **Manual checks:** Confirmed repository root; confirmed only `AGENT_BUILD_GUIDE.md` existed and it is unchanged; confirmed remote is empty and public; confirmed Git identity resolves to the owner's global config; confirmed `git status` shows only intended files.
- **Known limitations / blockers:** Docker not installed locally (Compose unverifiable on this machine).
- **Commit:** `7d8238d`
- **Push result:** Success — created `origin/main`
- **Next smallest task:** Slice 0.2

### Slice 0.2 — MVP specification
- **Date:** 2026-11-20
- **What changed:** Product vision, master PRD with testable acceptance criteria (IDs AUTH/WS/AGT/MDL/CHAT/KB/MEM/TOOL/USE/DATA), explicit exclusions, open questions, roadmap, ADR-0001 recording provisional decisions. Added `.gitattributes` to normalise line endings (LF).
- **Files/modules affected:** `docs/PRODUCT_VISION.md`, `docs/MASTER_PRD.md`, `docs/ROADMAP.md`, `docs/decisions/ADR-0001-provisional-product-decisions.md`, `.gitattributes`
- **Tests run:** Documentation review only (no code).
- **Manual checks:** Every in-scope MVP feature has an acceptance criterion; every excluded feature is listed; the 10-step MVP journey depends on no excluded feature.
- **Known limitations / blockers:** None.
- **Commit / push:** `f8837d4` — pushed to `origin/main`
- **Next smallest task:** Slice 0.3 — architecture and stack decisions

### Slice 0.3 — Technical foundation
- **Date:** 2026-11-20
- **What changed:** System architecture document; ADR-0002 (stack), ADR-0003 (server-side session auth), ADR-0004 (PostgreSQL-backed jobs).
- **Files/modules affected:** `docs/SYSTEM_ARCHITECTURE.md`, `docs/decisions/ADR-0002..0004`
- **Tests run:** Documentation review only.
- **Manual checks:** One framework/ORM/migration tool/queue/test approach per layer; modular monolith preserved; no duplicate package managers chosen.
- **Known limitations / blockers:** None.
- **Commit / push:** `273ef75` — pushed to `origin/main`
- **Next smallest task:** Slice 0.4

### Slice 0.4 — Reproducible local development
- **Date:** 2026-11-20
- **What changed:** FastAPI backend skeleton (settings with `SecretStr` DB URL, lazy engine, request-ID middleware, standard error format, `/api/health` liveness and `/api/health/ready` readiness). Next.js 15 frontend shell with central brand config, typed API client, and a System status panel (loading / ready / degraded / offline + Retry). `/api/*` rewrite to the backend. `.env.example` files (placeholders only), optional `docker-compose.yml` (pgvector/pg17 with healthcheck), README setup/run/test/shutdown/troubleshooting.
- **Files/modules affected:** `backend/**`, `frontend/**`, `docker-compose.yml`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend unit/API tests | PASS (9) | `backend: .venv\Scripts\python -m pytest` | liveness, readiness ok/not_configured/unavailable, no secret in response/logs, error format, request IDs, 500 safety |
| Backend lint/format | PASS | `ruff check .` / `ruff format --check .` | |
| Frontend component tests | PASS (5) | `frontend: npm test` | ready, not configured, DB down, offline + retry, proxy 502 |
| Frontend lint / types | PASS | `npm run lint` / `npm run typecheck` | |
| Frontend build | PASS | `npm run build` | |
| Integration with real DB | BLOCKED | — | no local DB credentials |
| Docker Compose | BLOCKED | — | Docker not installed on dev machine |

- **Manual checks:** Ran `uvicorn` → `GET /api/health` 200, `/api/health/ready` 503 `not_configured`. Ran `next start` → same response through the `/api/*` proxy; browser shows "Service degraded: The database is not configured…" with a Retry button.
- **Known limitations / blockers:** DB readiness never verified as `ok` against a real database yet (blocked as above). `starlette.testclient` emits a deprecation warning about `httpx`; harmless for now. `eslint@9` is flagged deprecated by npm but is what `eslint-config-next@15` supports. First `npm install` hung on a registry fetch and was retried with `--fetch-timeout`; noted in README.
- **Commit / push:** `1b8b785` — pushed to `origin/main`
- **Next smallest task:** Slice 1.1 (blocked on DB credentials)

### Slice 1.1 — Database and migrations
- **Date:** 2026-11-21
- **What changed:** Request-scoped SQLAlchemy session (no implicit commit, rollback on error). Models plus the initial Alembic migration for `users`, `workspaces`, `memberships` and `sessions`:
  - UUID keys via `gen_random_uuid()`, `timestamptz` everywhere
  - Case-insensitive unique email (`lower(email)` index)
  - Hash-only session tokens with `expires_at`/`revoked_at`
  - `owner`/`member` role check constraint
  - Hard-delete `ON DELETE CASCADE`
  - Alembic reads `DATABASE_URL` from settings.

  The test suite creates and drops its own `agently_test`/`agently_migrations_scratch` databases behind a `_test`/`_scratch` name guard, and DB tests skip loudly when `DATABASE_URL` is unset. Added a development-only idempotent seed script and `docs/DATABASE_DESIGN.md` (deletion behaviour, PRD DATA-1).
- **Plan:** `docs/plans/2026-11-21-1341-feat-database-and-migrations-plan.md`
- **Files/modules affected:** `backend/app/core/{database,model_mixins}.py`, `backend/app/models.py`, `backend/app/modules/{identity,workspaces}/`, `backend/alembic.ini`, `backend/migrations/`, `backend/scripts/seed_dev.py`, `backend/tests/*`, `backend/pyproject.toml`, `README.md`, `docs/DATABASE_DESIGN.md`, `docs/SYSTEM_ARCHITECTURE.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (44, incl. 21 DB tests that ran) | `backend: .venv\Scripts\python -m pytest` | Fresh-DB upgrade, downgrade/re-upgrade, no model drift, email/membership/role/FK constraints, both cascades, session lifecycle, seed idempotency, drop guard, no password in migration errors |
| Backend tests without DB | PASS (23) + SKIPPED (21) | `DATABASE_URL= .venv/Scripts/python -m pytest` (Git Bash) | Printed `21 database tests SKIPPED: DATABASE_URL not set`; the skipped tests are not counted as passes |
| Test sensitivity | Verified | temporarily broke the migration | Removing the workspace cascade and the email index failed 3 tests; restored |
| Backend lint/format | PASS | `ruff check .` / `ruff format --check .` | |
| Migrations on dev DB | PASS | `alembic upgrade head`, `alembic check`, `downgrade base`, `upgrade head` | `No new upgrade operations detected` |
| Seed script | PASS | `python -m scripts.seed_dev` (x2) | Created demo user/workspace, then no-op |
| Readiness | PASS | `curl.exe http://localhost:8000/api/health/ready` | `{"status":"ready","checks":{"database":"ok"}}` |
| Frontend tests / lint / types | PASS (5) | `npm test`, `npm run lint`, `npm run typecheck` | Unchanged |

- **Manual checks:** After test runs, `agently_test` and `agently_migrations_scratch` no longer exist and the dev `agently` database is untouched. The other databases on the server (`urbanpulse`, `urbanpulse_test`) are never used: the suite only uses its two fixed names.
- **Code review:** Run inline in one context by the implementing agent across correctness, testing, migration, security and standards. No reviewer subagents and no cross-model peer, so the review was not independent. Two minor fixes applied: corrected the ownerless-workspace wording in `docs/DATABASE_DESIGN.md`, and the health tests now also clear the cached session factory.
- **Known limitations / blockers:**
  - The ownerless-workspace gap stays open for Slice 1.3 (see above).
  - Two pytest runs at the same time on one machine would share and force-drop `agently_test`.
  - Windows PowerShell 5.1 deletes a variable set to `""`, so check the no-DB path from Git Bash (`DATABASE_URL= ...`).
  - No CI workflow yet.
- **Commit / push:** `7a9f7bc` (code), `2383ca8` (docs) — both pushed to `origin/main`.
- **Independent review (after commit):** 7 reviewer agents, no external model; verdict "Ready with fixes", no P0/P1. Follow-up fix `92f0b86`: a `?dbname=` query parameter in `DATABASE_URL` could point test engines at the dev database. Learnings: `docs/solutions/` (`1ff8e1e`). The open P2/P3 items (concurrent-run name collisions, a fully skipped run exits 0, no host check) are listed in `docs/solutions/best-practices/guarded-self-managing-test-databases.md`.
- **Next smallest task:** Slice 1.2 — authentication

### Slice 1.2 — Authentication
- **Date:** 2026-11-23
- **What changed:** Register, login, logout and `GET /api/auth/me` with revocable cookie sessions (Argon2id passwords, hash-only tokens, 14-day absolute lifetime). Strict Origin check on every state-changing request. Login and signup throttling in PostgreSQL (bounded, hashed keys; per IP, per account-and-IP pair, and a higher per-account ceiling). Auth event log without secrets. Route inventory test that fails for any unprotected new route. Minimal `/register`, `/login` and `/account` pages. Seed script: random password, local databases only. `ROLES` is now the source of the role check constraint. SQL error logs no longer include parameters; request bodies are limited to 64 KB.
- **Plan:** `docs/plans/2026-11-21-1428-feat-authentication-plan.md`
- **Files/modules affected:** `backend/app/core/`, `backend/app/modules/identity/`, `backend/migrations/versions/0002_auth_throttle_events.py`, `backend/scripts/seed_dev.py`, `backend/tests/`, `frontend/src/features/auth/`, `frontend/src/app/{register,login,account}/`, `docs/manual-checks/auth-browser-check.js`, ADR-0003, `docs/SYSTEM_ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (187) | `backend: .venv\Scripts\python -m pytest` | |
| Backend tests without DB | PASS (97) + SKIPPED (90) | `DATABASE_URL= .venv/Scripts/python -m pytest` (Git Bash) | Skips are loud and not counted as passes |
| Backend lint/format | PASS | `ruff check .` / `ruff format --check .` | |
| Test sensitivity | PASS (10 of 10 caught) | temporarily broke one guard at a time | Origin, IP count reset, commit before count, cleanup, throttled-row removal, revocation, expiry, missing commits, unprotected `/me` |
| Migrations on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head` | `check` does not compare check constraints; a unit test pins the role constraint text |
| Frontend | PASS (21) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser check through the real proxy | PASS (21) | see below | Exits 1 with the backend stopped, and with uvicorn's default proxy handling |
| Seed script on dev DB | PASS (no-op only) | `python -m scripts.seed_dev` | The demo user already existed; the create path is covered by tests |

- **Re-run the browser check** (repository root; backend with `--no-proxy-headers`, frontend running; `SIGNUP_LIMIT_PER_IP=100` and `LOGIN_LIMIT_PER_IP=200` in `backend/.env`):

  ```powershell
  node "<playwright-skill dir>\run.js" docs/manual-checks/auth-browser-check.js
  ```

- **Public routes (audit 2.1):** `GET /api/health`, `GET /api/health/ready`, `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`; outside production also `GET /api/docs`, `GET /api/openapi.json`, `GET /docs/oauth2-redirect`. Private: `GET /api/auth/me`.
- **Audit notes:** 2.3 not applicable (no email service); 2.7 not applicable (no OAuth provider); 6.1 client-IP source **Suspected** until a hosting target is chosen.
- **Review:** plan reviewed by six reviewers. Code reviewed twice: first by two independent reviewers, then, after those fixes, by the eleven `ce-code-review` reviewers (no P0/P1; no other-model reviewer was available). The implementing agent merged those findings itself instead of using the separate merge, validator and report steps. The simplify pass was not run. Fixed from review: uvicorn rewrote the client IP from `X-Forwarded-For` (real throttle bypass, reproduced in the browser check), SQL errors logged hashes, a lone-surrogate password returned 500, unlimited request bodies, IPv6 rotation, throttled attempts briefly counting against the account, a delete-order deadlock, seed host bypasses, and weak tests.
- **Known limitations / follow-ups:**
  - Databases seeded before this slice still hold the demo user with the old published password. Delete that user and its Demo Workspace, then re-seed. Done for the local dev database on 2026-11-23.
  - `ENVIRONMENT` defaults to `development`, so a deployment that forgets it gets no production checks. Fixed 2026-11-24: it defaults to `production`.
  - With Next.js as the only proxy, all users share one IP bucket (20 failed logins per 15 minutes, 5 signups per hour for everyone). Production needs an edge proxy that appends to `X-Forwarded-For`.
  - An attacker with several IPs can still reach the per-account ceiling of 50 and block that account's login while the attack lasts (accepted).
  - Not done: expired-session cleanup and a cap on active sessions, 503 instead of 500 on database outage in auth routes, the standard error format on a 413 (oversized body), a cap on concurrent password hashing (64 MiB each, up to 40 threads), a `__Host-` cookie name in production, CAPTCHA on signup (6.3), refusing a localhost `ALLOWED_ORIGINS` in production.
  - Emails are limited to printable ASCII.
  - The browser check left throwaway users in the dev database. Fixed 2026-11-24.
- **Not green:** gstack `/verify` could not run the backend tests on this machine: it calls `python3`, which is the Windows Store alias (`Python was not found`, exit 49). Its frontend lane passed. The same backend suite passes when run directly (table above).
- **Commit / push:** `db4c4ae` (backend), `3070b54` (frontend and browser check) — pushed to `origin/main`; the docs commit follows.
- **Next smallest task:** Slice 1.3 — workspace and membership

### Slice 1.3 — Workspaces and membership
- **Date:** 2026-11-23
- **What changed:** Registration creates a personal workspace in the same transaction. Create, list, open, rename and delete workspaces; list members, change roles, remove members, leave. Non-members get 404, members without the owner role get 403. The last owner is protected by row locks, and a person owns at most 20 workspaces. Pages `/workspaces` and `/workspaces/<id>`. No schema change. People cannot be invited yet (owner decision).
- **Plan:** `docs/plans/2026-11-23-1215-feat-workspaces-and-membership-plan.md`
- **Files/modules affected:** `backend/app/modules/workspaces/`, `backend/app/modules/identity/service.py`, `backend/tests/test_{workspaces_api,tenant_isolation,workspace_concurrency}.py`, `frontend/src/features/workspaces/`, `frontend/src/app/workspaces/`, `docs/manual-checks/workspace-browser-check.js`
- **Phase 1 exit-gate proof — tenant isolation matrix:** `backend/tests/test_tenant_isolation.py`, generated from the registered routes:
  - `test_every_route_uses_the_membership_check_or_is_allowlisted`: any new route must use the check or be allowlisted on purpose, whatever its path.
  - `test_outsider_gets_404_and_no_data`: every verb of every workspace and member endpoint, as another signed-in user. 404, no data, nothing changed in any table except the throttle log.
  - `test_own_workspace_does_not_open_another_tenants_objects`: own workspace id with another tenant's object id.
  - Also: 404 before body validation, 401 when signed out, 405 for other verbs, and lists never show another tenant.
- **Race proof:** `backend/tests/test_workspace_concurrency.py`. Separate connections; each race waits until PostgreSQL reports the requests blocked.
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (292) | `backend: .venv\Scripts\python -m pytest` | Concurrency file repeated without a failure |
| Backend tests without DB | PASS (115) + SKIPPED (177) | `DATABASE_URL= .venv/Scripts/python -m pytest` (Git Bash) | |
| Lint, format, `alembic check` | PASS | `ruff check .`, `ruff format --check .`, `alembic check` | No migration needed |
| Test sensitivity | PASS | removed one guard or lock at a time | Both locks, re-check under lock, limit lock, refresh order, membership filters, unguarded route: all caught. Removing only the route-level owner check changes nothing, because the service re-checks under the lock |
| Frontend | PASS (38) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser checks through the real proxy | PASS (14 + 21) | commands in `README.md` | Workspace and auth journeys |

- **Review:** two reviewers (tenant isolation and access control; data and concurrency). No P0/P1. Fixed: matrix recognised routes by path spelling, no foreign-object matrix, a rename could return 500 after succeeding, a narrow deadlock (the workspace row is now locked before the owner rows), a race test that could pass without the race, and invisible or misleading names. Then an owner-run ultrareview of the fixed code: two nits, both confirmed and fixed (a session ending, or the workspace disappearing, during create or delete; duplicated button and error markup). Those last fixes were tested but not re-reviewed.
- **Known limitations / follow-ups:**
  - Promoting a member who already owns 20 workspaces fails with `workspace_limit`, which tells the owner that fact. Unreachable until people can join a workspace.
  - Someone removed at the same moment as they request the member list can receive it one last time.
  - Accounts from before this slice have no workspace until they create one.
- **`/verify`:** runs on Windows now. `.gstack/pregate.json` points it at `scripts/run_tests.py`, which uses `backend/.venv` and runs each suite from its own folder. gstack reads that file from `origin/main`, so it applies once pushed. A test fails when a test file is missing from its mapping: add new test files there.
- **Commit / push:** `8d9e0fc` (backend), `bb657cd` (frontend and browser check), `4591457` (docs); review fixes and tooling follow. Pushed to `origin/main` together.
- **Next smallest task:** Slice 1.4 — dashboard shell

### Slice 1.4 — Dashboard shell
- **Date:** 2026-11-24
- **What changed:** One layout for all signed-in pages (sidebar on laptop, the same column behind a menu button below that) with a workspace switcher, Dashboard, Settings, Account and sign out. Sign-in and registration open the last-used workspace, or the first, or the create form. The dashboard shows the role and member count from the API and says agents are not available yet. Settings holds the existing member list and owner-only delete. The home page offers "Go to dashboard" when signed in. No backend or schema change.
- **Plan:** `docs/plans/2026-11-24-0927-feat-dashboard-shell-plan.md`
- **Last-used workspace:** browser storage, key contains the user id, value is the workspace id, nothing else. It survives sign-out, grants nothing, and blocked storage is tolerated (unit and browser tested).
- **Files/modules affected:** `frontend/src/features/{shell,workspaces,auth}/`, `frontend/src/app/`, `frontend/src/components/`, `frontend/src/lib/{lastWorkspace,usePageRouter}.ts`, `docs/manual-checks/`, `.gstack/pregate.json`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Frontend | PASS (73) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Test sensitivity | PASS (14 of 14 caught) | broke one guard at a time | Request order, remembered value, account change, session end, Back restore, focus, storage key, late navigation |
| Browser checks through the real proxy | PASS (90 + 21 + 14) | commands in `README.md` | Dashboard check: axe-core at 320, 375, 768 and 1280 px and in dark mode, keyboard, no horizontal scroll, server failure, blocked storage |
| Backend with real DB | PASS (292) | `.venv\Scripts\python -m pytest` | Unchanged; re-run for the exit gate |
| Backend lint, format, `alembic check` | PASS | | |

- **Review:** one focused reviewer (frontend and accessibility). No P0/P1. All five P2 findings fixed: a late answer could navigate someone off the page they moved to; layout and page could show two accounts after a sign-in in another tab; a page restored by Back could show signed-in data; no loading state between workspaces; switching workspace was not announced. Also fixed: focus lost on Retry, modified clicks, the sidebar disagreeing with a not-found page, page titles, delete wording, upper-case ids, test gaps. The fixes were tested but not re-reviewed. axe found two more, both fixed: sidebar content outside a landmark, and error screens without a heading.
- **Known limitations / follow-ups:**
  - If only the layout's refresh fails after creating a workspace, the switcher shows "None selected" until the next navigation or return to the tab.
  - On the home page, focus is lost if the visitor has already tabbed to "Create account" when the session check answers.
  - Back-restore protection is unit tested; the browser check cannot exercise it because Playwright's Chromium disables that cache.
  - Returning to a tab refreshes the layout, not the page's own data, unless the account changed.
  - Signing in always opens the dashboard, not the page where a session ended.
  - No screen-reader software was run; keyboard checks of the menu run at phone width, of the switcher at laptop width.
- **Commit / push:** `feat(dashboard)` and `docs` commits of 2026-11-24, pushed to `origin/main` together.
- **Next smallest task:** Slice 2.1 — agent data model and APIs

### Follow-up — fail-safe ENVIRONMENT and browser-check cleanup
- **Date:** 2026-11-24
- **What changed:** `ENVIRONMENT` now defaults to `production` (owner decision). A blank value stops startup. `backend/.env.example` and the local `backend/.env` already set `development`; the test suite selects `development` itself when nothing is set. The browser checks delete the accounts they register, through `backend/scripts/delete_check_accounts.py` (only `browser-check-*@example.com`, only `ENVIRONMENT=development` with a local database). The 17 accounts left by earlier runs were deleted.
- **Tests run / results:** backend 310 pass; without `backend/.env` 130 pass and 180 database tests SKIPPED; `ruff` clean. Restoring the old default fails 5 tests. Browser checks 91 + 22 + 15 pass, and only the demo user remains afterwards. Seed script runs.
- **Known limitations:** one full run ended with a teardown error dropping `agently_test`; cause found and fixed below. A browser check killed midway leaves its accounts: `python -m scripts.delete_check_accounts --all`.
- **Next smallest task:** Slice 2.1 — agent data model and APIs (not started, waiting for the owner)

### Follow-up — reliable drop of the test databases
- **Date:** 2026-11-24
- **What changed:** `DROP DATABASE ... WITH (FORCE)` also tries to terminate other roles' processes, and a non-superuser may not terminate an autovacuum worker. The test helpers now end only client connections of the current role, then use a plain DROP (which stops autovacuum itself), up to 5 tries 0.5 s apart while the database is in use. The final error lists pid, backend_type, usename and application_name of each holder. No privileges granted. PostgreSQL hides backend_type of other roles' processes, so an autovacuum worker shows as `hidden` with usename `none`.
- **Proof:** reproduced on PostgreSQL 18.6 with a real autovacuum worker: FORCE fails with the same error as before, the new drop succeeds. `backend/tests/test_db_drop.py` covers the filter; removing any of its four conditions fails the test.
- **Tests run / results:** backend 316 pass, twice; without a database 133 pass and 183 SKIPPED; `ruff` clean.
- **Next smallest task:** Slice 2.1 — agent data model and APIs (not started, waiting for the owner)

### Slice 2.1 — Agent data model and APIs
- **Date:** 2026-11-24
- **What changed:** Agents and immutable configuration versions (migration `0003`). List, view, create, edit, duplicate, pause, resume, archive and restore for any member; permanent delete for owners only. Edits state the version they started from (409 when outdated); a save that changes nothing makes no version. Limits: 50 agents per workspace (archived included) and 60 create/edit/duplicate requests per user per 10 minutes, both configurable; 200 versions per agent. One rule decides whether an agent may run. The model reference exists but stays empty until 3.1.
- **Plan and ADR:** `docs/plans/2026-11-24-1020-feat-agent-data-model-and-apis-plan.md`, `docs/decisions/ADR-0005-agent-deletion.md`. The ADR changes the PRD (owner-only delete) and records the conversation/execution cascade for Slice 3.2 and that usage rows survive deletion of agents, executions and workspaces.
- **Isolation:** every agent route uses the membership check and joined the matrix automatically; until a real agent was supplied for the attacks, every route with an agent id failed the suite. New for all routes: the rightful owner must not get 404, someone in two workspaces cannot cross them, one path parameter is attacked at a time, and reads of your own workspace may not show another's data.
- **Files/modules affected:** `backend/app/modules/agents/`, `backend/app/core/{text,config}.py`, `backend/app/modules/{workspaces,identity}/`, `backend/migrations/versions/0003_agents.py`, `backend/tests/`, `.gstack/pregate.json`, `docs/`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (526) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend tests without DB | PASS (133) + SKIPPED (379) | `DATABASE_URL= .venv/Scripts/python -m pytest` (Git Bash) | Run before the review fixes |
| Lint and format | PASS | `ruff check .`, `ruff format --check .` | |
| Migrations on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | |
| Test sensitivity | 23 of 25 caught | broke one guard at a time | The two others, the early owner check on delete removed or reordered, are covered by a second layer, so nothing observable changes. 24 ran before the review fixes, the lock-release one after |

- **Review:** one focused reviewer (security and concurrency), no external model. No P0/P1. Fixed: an unchanged edit kept its locks until the response was sent (P2); matrix loopholes for future collection and nested routes (P2); two test gaps (P3). Recorded: account deletion must lock workspaces first (`docs/DATABASE_DESIGN.md`).
- **Known limitations:**
  - AGT-3's chat error waits for Phase 3; only the run rule exists.
  - Bodies that are not JSON get 422 before any check and are not counted by the write limit. Requests refused with 404 are not counted either.
  - Agent writes take turns within a workspace. There was no lock timeout until Slice 2.2.
  - No screens, no version history or rollback, no model choice.
- **Commit / push:** `feat(agents)` commit of 2026-11-24, pushed to `origin/main`.
- **Next smallest task:** Slice 2.2 — My Agents interface

### Slice 2.2 — My Agents interface and write timeouts
- **Date:** 2026-11-24
- **What changed:** My Agents: list (current and archived), agent page with every action, one form for create and edit. Delete is offered to owners only and needs the typed name. Nothing changes on screen before the server confirms; an unclear outcome is said to be unclear. Conflicting edits keep the typed text and never overwrite. Live instructions counter with a client-side limit. Leaving with unsaved text asks first (close, reload, links, Back, sign out, ended session); no drafts. User text is plain text only (audit 5.2). The dashboard shows the real agent count. Agent and workspace writes give up after 5 s waiting for a lock, and the database ends one stalled for 30 s; both answer 503 `busy`.
- **Plan:** `docs/plans/2026-11-24-1112-feat-my-agents-interface-plan.md`
- **Files/modules affected:** `frontend/src/features/agents/`, `frontend/src/app/(app)/workspaces/[id]/agents/`, `frontend/src/lib/`, `frontend/src/features/{auth,shell,workspaces}/`, `backend/app/core/`, `backend/app/modules/workspaces/service.py`, tests, `docs/manual-checks/`, `.gstack/pregate.json`, docs
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (545) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend tests without DB | PASS (133) + SKIPPED (412) | `DATABASE_URL= .venv/Scripts/python -m pytest` (Git Bash) | |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Frontend | PASS (123) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser checks, production build | PASS (116 + 99 + 22 + 15) | `docs/manual-checks/` | agents, dashboard, auth, workspace |
| Test sensitivity | 22 of 22 caught | broke one guard at a time | Two were missed at first; both tests were fixed |

- **Review:** one focused frontend and accessibility review by the implementing agent, so not independent. Fixed: links and buttons inside an alert region, focus lost on the count's Retry, unclear message when the agent is gone while saving.
- **Known limitations:**
  - The member view without delete is covered by component tests only: nobody can be invited yet.
  - A different account signing in from another tab discards typed text without asking, so one account never sees another's.
  - After a create, Back opens an empty create form.
  - The lock timeout applies to each lock. On Windows the server's reason for closing a connection is lost, so any connection lost during a limited write, except at COMMIT, is reported as `busy`.
  - Next.js can leave an unused second title element in the page; the tab title is correct.
  - One browser-check run timed out waiting for Restore; not reproduced in 80 targeted repeats or the later full runs, cause unknown.
- **Commit / push:** `feat(agents)` commit of 2026-11-24, pushed to `origin/main`.
- **Next smallest task:** Slice 2.3 — Prompt-to-Agent builder

### Slice 2.3 — Prompt-to-Agent builder
- **Date:** 2026-11-24
- **What changed:** Members answer five questions and get a draft in the agent form, which they edit and save themselves. Generating saves nothing. Output must be one JSON object of exactly name, purpose, description and instructions, without duplicate keys or hidden characters; anything else is rejected whole, without retries. Answers are escaped inside `<user_answer>` tags; a snapshot test holds the exact prompt. Limits: 10 generations per user and 30 per workspace per hour, 1,000 characters per answer, 3,000 together, 8 calls at once per process. New provider interface (system, user and assistant messages, timeout, output token limit; text and token counts) with a mock only. Without a provider the option is hidden; production refuses the mock.
- **Also:** only one backend test run at a time can use the test databases (PostgreSQL advisory lock); a second one stops at once with a clear message.
- **Plan:** `docs/plans/2026-11-24-1228-feat-prompt-to-agent-builder-plan.md`
- **Files/modules affected:** `backend/app/modules/{providers,agent_builder}/`, `backend/app/modules/{agents,identity}/`, `backend/app/core/config.py`, `backend/tests/`, `frontend/src/features/agents/`, `frontend/src/lib/unsavedChanges.ts`, `docs/`, `.gstack/pregate.json`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (883) | `backend: .venv\Scripts\python -m pytest` | No skips, run alone |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Frontend | PASS (150) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser checks, production build | PASS (42 + 116 + 99 + 22 + 15) | `docs/manual-checks/` | builder, agents, dashboard, auth, workspace; mock set for the test server only |
| Test sensitivity | 41 of 42 caught | broke one guard at a time | The other was redundant code, removed |
| Real provider | BLOCKED | | No key. The prompt-to-agent part of the Phase 2 exit gate is proven with the mock only |

- **Review:** one independent security reviewer on the backend, no external model. No P0/P1. Fixed: single joiners could carry hidden text between visible letters; slow calls could occupy every worker thread; a cleanup test that proved nothing; adapter errors and wrong return values could leak text or cause a 500; duplicate keys; rare invisible characters; invisible characters in source. Changes after the review, including the test lock, were not reviewed independently. The frontend was self-reviewed.
- **Known limitations:**
  - The flags of England, Scotland and Wales make a draft invalid (owner decision: recorded, not fixed). So do right-to-left marks, Thai zero-width spaces, soft hyphens, CJK and Mongolian variation selectors, and emoji newer than Python's Unicode tables.
  - Joiners inside Arabic and Indic words, emoji styles and no-break or thin spaces stay allowed and could still carry a little hidden data. Many stacked accents can obscure text. Instructions typed by hand are not checked for hidden characters.
  - Hidden characters in an answer are not refused up front: if the draft repeats them, the generation is used up and the message speaks of the AI's draft.
  - Schema checks cannot judge what instructions say. The mock follows no instructions, so a real model's resistance to injection is untested.
  - A validation error names an unknown field the caller sent, as everywhere in the API.
  - A crash between recording the two limits counts one attempt without a call; simultaneous requests at a limit can refuse each other, but never exceed it.
  - Untested: that the user limit is checked before the workspace limit (either order gives the same result today), and parallel generations against the limits (the shared throttle has such a test). The source-text check that generation cannot write agents is weak; the checks that no agent exists are the real guard.
  - `backend/.env` was left unchanged: add `MODEL_PROVIDER=mock` there to use the builder locally.
- **Commit / push:** `feat(agents)` commit of 2026-11-24, pushed to `origin/main`.
- **Next smallest task:** Slice 2.4 — Agent configuration and versions (not started, waiting for the owner)

### Local fix — dev server port
- **Date:** 2026-11-24
- **What changed:** `npm run dev` uses port 3000 or stops. A leftover `next start` from the Slice 2.3 checks held 3000, so Next.js moved to 3001; pages loaded, because cookies ignore ports, but every write came from `http://localhost:3001` and was refused. The Origin check is unchanged.
- **Checked:** Edge, headless: 403 on 3001 and a draft on 3000; then a draft on the restarted dev server on 3000. `/verify` green.
- **Commit / push:** `063ee62`, pushed to `origin/main`.

### Slice 2.4 — Agent configuration and versions
- **Date:** 2026-11-24, finished 2026-11-25
- **What changed:** Version history (20 per page, with the names of the changed fields), a read-only view of each version, and rollback. Rollback saves a copy as a new version and records its source (migration `0004`); no version is ever changed. It follows the rules of editing: 409 when stale, 200 versions, not while archived, write limit, nothing saved when nothing changes; a version that breaks today's rules is refused. Savers are shown by email only while they are members, otherwise "Former member". Versions have unique ids in URLs. The limit message now names duplicating as the way on.
- **Isolation:** version routes joined the matrix automatically. New for every route naming an object inside another: both ids are attacked with a sibling agent of the same workspace, in both directions, with a positive control and a planted unguarded route.
- **Plan:** `docs/plans/2026-11-24-1521-feat-agent-versions-plan.md`. Assumptions made while the owner was away are listed there.
- **Files/modules affected:** `backend/app/modules/agents/`, `backend/migrations/versions/0004_agent_version_source.py`, `backend/tests/`, `frontend/src/features/agents/`, `frontend/src/lib/focusContent.ts`, `frontend/src/app/(app)/workspaces/[id]/agents/[agentId]/versions/`, `docs/`, `.gstack/pregate.json`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (995) | `backend: .venv\Scripts\python -m pytest` | No skips, final code |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | |
| Frontend | PASS (181) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser checks, production build | PASS (59 + 116 + 42 + 99 + 22 + 15) | `docs/manual-checks/` | versions, agents, builder, dashboard, auth, workspace. The test backend started before the last review fix to the rollback rule check, which only backend tests cover |
| Test sensitivity | 44 of 46 caught | broke one guard at a time | Backend 33 of 35, frontend 11 of 11. Survivors: the agent row lock (the workspace lock already makes writes take turns) and the query limit of a page (the result is cut to 20 anyway). One survivor was a missing test, added. The run was interrupted by low memory and finished later |
| Backend tests without DB | NOT RUN | | |

- **Also fixed:** `test_production_starts_when_configured` read the developer's `backend/.env` and failed once it named the mock. The test now sets the value; the guard is unchanged.
- **Review:** one independent reviewer (security and concurrency), by reading only, no external model. No P0/P1. Fixed: a busy rollback did not offer the latest state (P2); the matrix had no planted unguarded route; its control accepted only 200; rollback could restore text that today's rules would clean up (P3s). Changes after the review were not reviewed again.
- **Known limitations:**
  - P3, recorded: the matrix attacks ids in paths only. A version id in a query string or body would need its own test; no route has one.
  - P3, recorded: if an agent is edited, archived and restored by others while a rollback is refused, the page moves to the newer version number without asking for a reload. It shows the number.
  - Reading a page of history loads the instructions of up to 21 versions on the server; they are not sent.
  - The rollback screen for members is covered by component and API tests only: nobody can be invited yet.
  - Guide 2.4 "execution metadata can identify the version" is BLOCKED until executions exist (Phase 3). Versions have permanent ids and numbers for it.
  - No side-by-side diff, labels or deletion of versions.
- **Commit / push:** `feat(agents)` commit of 2026-11-25, pushed to `origin/main`.
- **Next smallest task:** Slice 3.1 (waiting for the owner)

### Slice 3.1 — Provider contract and Gemini adapter
- **Date:** 2026-11-25
- **What changed:** A Gemini adapter chosen with `MODEL_PROVIDER=gemini`, streaming on the provider interface and the mock, a tool-call type that nothing uses, an allowed-model list, a server-wide spending limit (migration `0005`), a hard deadline, silent HTTP libraries, and a notice of who receives the answers that the server enforces. Agents' `model` field stays empty. Tests cannot use a real key or the network.
- **Plan:** `docs/plans/2026-11-25-1240-feat-gemini-provider-plan.md`. Decision: ADR-0006 (Gemini as the first provider).
- **Files/modules affected:** `backend/app/modules/{providers,agent_builder}/`, `backend/app/core/{config,logs}.py`, `backend/migrations/versions/0005_provider_spend.py`, `backend/scripts/gemini_check.py`, `backend/tests/`, `frontend/src/features/agents/`, `docs/`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1164) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend lint/format, migration on dev DB | PASS | `ruff check .`, `ruff format --check .`, `alembic upgrade head`, `check` | |
| Frontend | PASS (194) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Browser check, production build, mock | PASS (54) | `docs/manual-checks/builder-browser-check.js` | Other browser checks not re-run |
| Test sensitivity, backend | 70 of 70 caught | broke one guard at a time | 67 at first; the three survivors were missing tests, added. 15 of them cover the review fixes and refusal logging. Frontend guards not mutated |
| Real provider | PASS (draft and stream) | `python -m scripts.gemini_check --send` | 2026-11-25, three calls, `gemini-3.5-flash-lite`, free tier. Draft: valid, no fence, 409 tokens in, 131 out, 2.6 s. The first stream prompt (counting to thirty) got `provider_refused`, cause not recorded; refusal reasons from a fixed list are now logged, and with a new prompt the stream passed: 6 pieces, 29 in, 102 out, 1.6 s |

- **Review:** owner-run ultrareview of `a715c17`: one normal finding, two nits. Fixed: answers were lost when drafts were switched off while the form was open; the Gemini provider was rebuilt on every request. Also fixed, by the owner's decision of 2026-11-26: calls never sent, or refused with 401 to 404 or 429, give their reservation back (the review showed that they could block drafts for a day). That those statuses are free is our inference. The fixes were not reviewed again.
- **Known limitations:** the spending limit rests on Google's token counts and our price list; the tier is declared, not detected; `provider_spend` is never cleaned up; opening a database connection for a reservation is not covered by the provider deadline.
- **Commit / push:** branch `slice-3.1` merged into `main` and pushed on 2026-11-26. The local `.env` is switched to Gemini after the push.
- **Next smallest task:** Slice 3.2 — Conversation and message storage (not started, waiting for the owner)

### Slice 3.2 — Conversation and message storage
- **Date:** 2026-11-26 (owner away)
- **What changed:** Private conversations between one person and one agent: create, list, read in pages, delete (migration `0006`). Only the creator can reach one; owners and teammates get the 404 of a missing id. Every assistant message names a version of the same agent, enforced by the database. Storing messages is internal; no route accepts any. Deleted with the agent, workspace, account, or when the person leaves or is removed. Numbers: 8,000 and 32,000 characters, 500 messages, 200 conversations per person and agent, 30 created per hour.
- **Log safety:** `hide_parameters` was already on, but PostgreSQL's error details repeat whole rows. The engine now keeps only the primary message, also for the server's own traceback logging. SQLAlchemy and psycopg stay at WARNING at every `LOG_LEVEL`, because SQLAlchemy logs result rows at DEBUG.
- **Isolation:** all five routes joined the matrix by themselves. New: an owner and a member of the same workspace attack every route that names something private, with positive controls; a planted unguarded route is caught; a conversation may be named in paths only.
- **Plan:** `docs/plans/2026-11-26-0215-feat-conversation-storage-plan.md`, with the assumptions made while the owner was away.
- **Files/modules affected:** `backend/app/modules/conversations/`, `backend/app/core/{config,database,logs}.py`, `backend/app/modules/{agents,identity}/`, `backend/migrations/versions/0006_conversations.py`, `backend/tests/`, `.gstack/pregate.json`, docs
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1336) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | |
| Test sensitivity | NOT RUN | 36 guards prepared | Stopped by the system for low memory before the first result; not restarted. It left one guard removed in the working tree, which was restored before the final test run and the commit |
| Frontend | unchanged | | |

- **Review:** one independent reviewer (privacy and isolation), by reading only. No P0, P1 or P2. Five P3s; four fixed: weak concurrency tests, a DEBUG test that proved nothing, a matrix rule that knew only one parameter name, and missing `Cache-Control: private, no-store`. The fixes were not reviewed again.
- **Known limitations:**
  - P3, recorded: PostgreSQL's own server log (see "Must fix before any deployment"). Not reachable through `store_message` today.
  - Collections have no id to attack: the conversation list has its own test, a future aggregate would need one.
  - The list shows dates and counts only; titles are deferred.
- **Commit / push:** `feat(conversations)` commit of 2026-11-26, pushed to `origin/main`.
- **Next smallest task:** Slice 3.3 — Runtime service without tools

### Slice 3.3 — Runtime service without tools
- **Date:** 2026-11-26 (owner away)
- **What changed:** `POST .../conversations/<id>/messages` stores the person's message, asks the model with the agent's current version and recent answered history, and stores the answer with that version. The agent's configuration is in the system message only; user messages are escaped inside tags. Repeating a request never duplicates a message or call. Every attempt has an `executions` record without text (migration `0007`). Closing a run cancels it. One answer at a time per conversation; 60 messages per person and 200 per workspace and hour.
- **How it works:** `docs/AI_RUNTIME.md`. **Plan:** `docs/plans/2026-11-26-0240-feat-agent-runtime-plan.md`, with decisions and assumptions made while the owner was away.
- **Files/modules affected:** `backend/app/modules/runtime/`, `backend/app/modules/{conversations,providers,agent_builder,identity}/`, `backend/app/core/config.py`, `backend/migrations/versions/0007_executions.py`, `backend/tests/`, `.gstack/pregate.json`, docs
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1456) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | |
| Test sensitivity | 37 of 43 caught | broke one guard at a time, in a copy outside the repository | One of them only after a weak cross-conversation test was fixed. The six survivors are redundant: the conversation key cascades too, joins already need an answer, Python closes an abandoned stream, store_message checks the text again |
| Real provider | BLOCKED | | Mock only |

- **Review:** one independent reviewer (privacy, isolation, concurrency, money), by reading only. No P0 or P1. Fixed: unanswered messages used up the history window (P2); repeats of answered messages were refused by checks for new calls, text typed under one data notice was sent under another, a busy database claimed that nothing had changed, weak race tests (P3s). The fixes were not reviewed again.
- **Known limitations:**
  - P3, recorded: a crashed run's record says `running` until the next accepted message.
  - P3, recorded: one person can hold all 8 answer slots of a process for a while.
  - P3, recorded: lock waits plus the call can exceed the 30 seconds of the Next.js proxy. Repeating with the same id is safe.
  - How a real model resists prompt injection is untested. Agents have no tools.
  - The agent's instructions and a person's messages go to Google when Gemini is on.
- **Commit / push:** `feat(runtime)` commit of 2026-11-26, pushed to `origin/main`.
- **Next smallest task:** Slice 3.4

### Slice 3.4 — Chat interface and streaming
- **Date:** 2026-11-26 (owner away)
- **What changed:** A conversation list per agent and a chat page. Answers stream in as they are made (`POST .../messages/stream`, server-sent events), and a Stop button cancels them (`POST .../messages/stop`). Sending, answering, complete, stopped and failed are announced; failed and stopped messages can be retried with the same request, also after a reload. Loading, empty, error, not found, paused, archived and no-provider states. All text is plain text: no Markdown, no HTML. The data notice now also names the conversation so far and the agent's instructions. Owners are warned that deleting an agent or workspace deletes everyone's private conversations.
- **Found by the browser check:** the Next.js proxy keeps the backend connection open for 25 to 40 seconds after the browser stops reading, so a stopped answer kept running and blocked a retry. Fixed with the explicit stop route, which a running answer checks about once a second. A fix that only closed the stream better was tried, proved nothing, and was removed.
- **Also fixed:** Slice 3.3 changed the wording of `disclosure_changed`, which broke `builder-browser-check.js`. Now "Nothing was sent." **`main` (96ef4de) still has the old wording and fails that browser check until this branch is merged.**
- **Plan:** none written. The owner's Step 3 brief was the plan, with recommended options: separate list and chat pages, Enter sends and Shift+Enter starts a new line, plain text instead of Markdown (no renderer added), and the builder's notice reused for chat.
- **Files/modules affected:** `frontend/src/features/chat/`, `frontend/src/app/(app)/workspaces/[id]/agents/[agentId]/conversations/`, `frontend/src/features/{agents,workspaces}/`, `backend/app/modules/{runtime,providers}/`, `backend/app/core/config.py`, `backend/tests/`, `docs/manual-checks/`, `docs/AI_RUNTIME.md`, `.gstack/pregate.json`, `README.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1504) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Frontend | PASS (220) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | 26 new chat tests, XSS included |
| Browser checks, production build, mock (`slow`) | PASS (46 + 116 + 54 + 99 + 22 + 15 + 59) | `docs/manual-checks/` | chat (new), agents, builder, dashboard, auth, workspace, versions. Axe and no horizontal scroll at 320, 375, 768 and 1280 px, and dark |
| Test sensitivity | 7 of 8, then 8 of 8 | broke guards one at a time, in a copy | Stopping one conversation stopped every running answer without a failing test: a test was added |
| Real provider | BLOCKED | | Mock only |

- **`/verify`:** NOT_READY, `tests=TIMEOUT`: its backend lane passed (1504 in 586 s), then the frontend lane ran out of time. Not a failure, not worked around; the frontend suite passes on its own (220).
- **Review:** self-review only (the owner runs `/code-review ultra`). Recorded: Stop pressed before the server has stored the message stops nothing, and behind the proxy the answer may then still be stored while the page says "Stopped".
- **Known limitations:** no Markdown; long conversations show 50 messages first with "Show earlier messages"; the list shows the newest 100 conversations; conversations have no titles; there is no screen for removing members.
- **Commit:** merged into `main` with the review fixes below.

### Slice 3.4 — Fixes from the owner's cloud review (`/code-review ultra`)
- **Date:** 2026-11-27
- **Findings:** 10 (4 normal, 6 nits), all fixed, each with tests.
- **What changed:**
  1. A stream whose connection closed before its first event never closed its run: the slot (8 per process) was lost and the record stayed `running`. The response now closes its events however it ends, also when the body was never read.
  2. Stop targets one message: `POST .../messages/stop` takes `{"request_id"}`. It only records a request (`executions.stop_requested_at`, migration `0008`); the run cancels its model call, waits for it to end, gives the slot back, and only then records `cancelled`/`stopped`. So one conversation never holds two slots, and the conversation stays busy until the call has really ended. The model call runs on its own thread, so a stop is noticed within about a second also while the model sends nothing. Providers take a `cancel` event (contract, spending wrapper, mock, Gemini). Stop waits up to 5 seconds for the end, so Retry right after works.
  3. The page: after a stop or failure, pending is cleared, so a new message can be sent at once. It reloads the newest messages and says what the server kept: the answer ("saved after all"), the message without an answer (Retry), or nothing (the text goes back into the box). Retry is offered only for a message the server has, and is always treated as possibly stored. Retry stays hidden until the server has handled the stop.
  4. A stopped answer is reported as "stopped", not "took too long", also when it was complete before the next check.
  5. A test that never covered a provider error in the middle of a stream now does (`provider_timeout`).
  6. The `slow` mock keeps to the timeout of the whole stream, and stops when cancelled.
  7. A stopped run records its end once (one transaction, one warning); a run given up by others records nothing more.
- **Files/modules affected:** `backend/app/modules/{runtime,providers}/`, `backend/migrations/versions/0008_execution_stop_requests.py`, `backend/tests/test_{runtime,gemini,spending,tenant_isolation,conversations}.py`, `frontend/src/features/chat/`, `docs/AI_RUNTIME.md`, `docs/manual-checks/chat-browser-check.js`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1522, in 6 chunks of at most 6 files) | `backend: .venv\Scripts\python -m pytest` | No skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | `0008` |
| Frontend | PASS (225) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | 5 new chat tests |
| Browser checks, production build, mock (`slow`) | PASS (48 + 116 + 54 + 99 + 22 + 15 + 59) | `docs/manual-checks/` | chat (2 new checks: Retry at once after a stop, a new message right after a stop), agents, builder, dashboard, auth, workspace, versions. Auth needs uvicorn's `--no-proxy-headers` |
| Test sensitivity, this fix | backend 17 of 18, frontend 8 of 9 | broke guards one at a time, backend in a copy | Backend: freeing the slot before settling was missed, a test was strengthened and now catches it; Gemini's worker check of the caller's cancel was redundant and was removed. Frontend: the survivor adds a `pending` check that is redundant once pending is cleared |
| Test sensitivity, Slice 3.2 (rerun) | 32 of 36 | one guard at a time, one test file per process, in a copy | First 31: a database check against a negative message count had no test; added. Survivors: the workspace clause of the creator filter and the delete's own 404 are redundant (the agent is the workspace's; the route's dependency 404s first); `updated_at` is also set by the ORM; the stale-count guard (`populate_existing`) needs a two-connection race test, not written |
| Real provider | PASS, after the merge | `backend/scripts/chat_check.py` | See the Phase 3 exit gate: 4 calls |

- **`/verify`:** `READY_FOR_SHIP tree=d4de833b862d checks=tests not_covered=none` (829 s, `--timeout 2400`). For this, `scripts/run_tests.py` now runs backend files 6 at a time, one pytest process after another (the whole suite in one process needs more memory than is free); a test covers it. The default 600 s limit is too short for the batched suite.
- **Known limitations:**
  - A stop that reaches the server before it has stored the message stops nothing; the page then shows what was kept, and the answer may arrive later (a retry is refused with `answer_in_progress` until then).
  - A Gemini worker waiting for the network may outlive a cancelled call until the connection gives something or its timeout; the call's runtime slot is free at once, its Gemini worker slot (16) is not.
  - The partial text of a stopped or failed answer is not kept on screen.
  - P3, open: no test for the stale message count that `populate_existing` prevents (Slice 3.2).
- **Commit / push:** `fix(chat)` commit on `slice-3.4`, merged into `main` and pushed. Branches `slice-3.1` and `slice-3.4` deleted.
- **Also added:** `backend/scripts/chat_check.py`, the Phase 3 real-provider check (used in the next step).
- **Next smallest task:** the Phase 3 exit gate, then Slice 4.1

### Slice 4.1 — Secure upload and source records
- **Date:** 2026-11-27 (owner away; worked autonomously, decisions below are assumptions)
- **What changed:** Members upload PDF, DOCX, TXT and Markdown files to an agent (`POST .../agents/<id>/sources`, the file as the raw body, its name percent-encoded in `X-File-Name`), list them, read one's status, and delete them. The type is decided by the content; the extension and declared type must agree. SVG and HTML are refused by name, declared type and content; PDFs naming `/JavaScript`, `/JS` or `/Launch`, DOCX with macros, encrypted entries, too many entries or bomb ratios are refused. 10 MB per file (checked before and while reading), 200 MB per workspace (under the workspace lock), 100 sources per agent, the same content once per agent, 30 uploads per person and 100 per workspace per hour. Files are stored under 32 random hex characters in `backend/var/knowledge` (ignored by git; any other folder inside the repository is refused), created exclusively with mode 0600. No route returns a file. Deleting a source, its agent or its workspace removes the files; `scripts.sweep_knowledge_files` removes files without a record that are over an hour old. File names and contents are never logged. Migration `0009`.
- **Assumptions (owner away):** sources are shared by the workspace like agents (any member uploads, lists, deletes); the raw body instead of multipart, so the body is counted while read; no download route; archived agents take no files, paused ones do; no interface yet (the guide puts "inspect and remove knowledge sources" in Slice 4.4); status values for 4.2 fixed now.
- **Plan:** `docs/plans/2026-11-27-1720-feat-secure-upload-plan.md`
- **Files/modules affected:** `backend/app/modules/knowledge/`, `backend/app/modules/{agents,workspaces,identity}/service.py` and `throttle.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/migrations/versions/0009_knowledge_sources.py`, `backend/scripts/sweep_knowledge_files.py`, `backend/tests/`, `.gitignore`, `.gstack/pregate.json`, `backend/.env.example`, `docs/DATABASE_DESIGN.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1645, in 6 batches via `/verify`) | `backend: .venv\Scripts\python -m pytest`, in chunks | No skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | `0009` |
| Isolation matrix | PASS (423) | `test_tenant_isolation.py`, `test_route_inventory.py` | Every source route, with a real source of the other tenant and of a sibling agent |
| Test sensitivity | 39 of 39 caught | one guard at a time, one test file per process, in a copy | |
| Frontend | unchanged | | |

- **Review:** one independent reviewer, reading only. No P0. Fixed: P1, an upload held a pooled database connection idle in a transaction while its body arrived (15 slow uploads would have blocked every request); P2, file names reached uvicorn's access log through the query string (now a header). Fixed P3s: a test that never reached the code it named, no test over the app-wide 64 KB body limit, a corrupt DOCX entry gave 500, the storage-folder guard allowed most of the repository (a public one), `/JS` followed by a line break passed. Recorded P3s below.
- **`/verify`:** `READY_FOR_SHIP tree=1a67b34b6427 checks=tests not_covered=none` (1,018 s). The first run failed one test, which lists every table and did not know the new one; fixed and run again.
- **Known limitations:**
  - P3, recorded: body chunks are written to disk on the event loop (bounded, small writes).
  - P3, recorded: a commit that fails after the server committed it would leave a record whose file was removed (rare; needs a connection loss during COMMIT).
  - P3, recorded: the DOCX limits trust the sizes the archive declares. Slice 4.2 must count the bytes it really unpacks.
  - The PDF script check is a heuristic: compressed objects or escaped names can hide a script. No stored file is ever served, so it cannot run here.
  - The storage cap counts stored files only, not their later chunks and vectors.
  - Orphan files are removed by a script, not on a schedule (the Slice 4.2 worker can run it).
- **Commit / push:** `feat(knowledge)` commit, merged into `main` and pushed; branch `slice-4.1` deleted.
- **Next smallest task:** Slice 4.2 — asynchronous document processing

### Slice 4.2 — Asynchronous document processing
- **Date:** 2026-11-27 (owner away; decisions below are assumptions)
- **What changed:** An upload now enqueues a job in the same transaction (`jobs` table, ADR-0004). A separate worker (`python -m app.worker`) claims one job at a time with `FOR UPDATE SKIP LOCKED`, takes over jobs whose worker died once their lease ends, and turns the source into chunks of about 1,200 characters with 200 of overlap (`knowledge_chunks`), with page numbers for PDFs. Extraction runs in a child process with a 60 s timeout and a 512 MB memory cap: PDF with pypdf 7.2.0, DOCX streamed through expat with every DTD refused and the really unpacked bytes counted, TXT and Markdown as stored. Limits: 500 pages, 2,000,000 characters, 20 MB of DOCX XML. Statuses `pending` → `processing` → `ready` or `failed` with a fixed code and text (`text_empty` says that scans need text recognition, which does not exist). Failures that may pass are retried after 30 s and 2 min, at most 3 attempts; failures in the document are not. Re-running replaces a source's chunks; a source deleted meanwhile stays deleted. The worker also sweeps orphan files every 10 minutes. No document text in logs: the child's stderr is never read and log lines carry ids and codes. Migration `0010` also queues sources uploaded before it.
- **Assumptions (owner away):** pypdf for PDFs (pure Python, maintained, no dependencies); one child process per document; the worker is started by hand next to the API in development; no "reprocess" action (delete and upload again); chunk size 1,200/200.
- **Plan:** `docs/plans/2026-11-27-1900-feat-document-processing-plan.md`
- **Files/modules affected:** `backend/app/modules/jobs/`, `backend/app/modules/knowledge/{extract,chunking,processing,models,schemas,service}.py`, `backend/app/worker.py`, `backend/app/models.py`, `backend/migrations/versions/0010_jobs_and_knowledge_chunks.py`, `backend/requirements.txt`, `backend/constraints.txt`, `backend/tests/`, `.gstack/pregate.json`, `README.md`, `docs/DATABASE_DESIGN.md`, `docs/decisions/ADR-0004-background-jobs.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1684, in 6 batches via `/verify`) | `gstack-checks run --timeout 2400` | No skips. Run on 2026-11-28, after the machine had memory again |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration on dev DB | PASS | `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head`, `check` | `0010` |
| End to end, mock, dev DB | PASS | upload through the API, then the real worker process | A two-page PDF and a TXT became ready, a PDF without a text layer failed as `text_empty`; the worker log held no document text. It first found that the worker process could not resolve foreign keys (fixed) |
| Test sensitivity | 23 of 25 caught | one guard at a time, one test file per process, in a copy | The first run was stopped for low memory after 3; the other 22 ran on 2026-11-28. First 17 of 22: three tests were strengthened (a rerun that crashed but left the old chunks looked fine; an honest but large DOCX body was never tested; `extract` itself was never asked about empty text) and now catch theirs. Two survivors are redundant: the database refuses page 0 too, and pypdf refuses to read an encrypted PDF that was not decrypted |
| Frontend | unchanged | | |

- **Review:** one independent reviewer, reading only. No P0. Fixed: P1 (a source whose attempts all died stayed "processing"), three P2s (UTF-16 passed the DTD byte check, a failing sweep killed the worker, no memory cap on the child) and five P3s. See the plan.
- **`/verify`:** `READY_FOR_SHIP tree=1360bdd29f17 checks=tests not_covered=none` (1,118 s), after the strengthened tests. An earlier run of the unchanged code was also READY (1,681 tests).
- **Known limitations:**
  - The Windows memory cap is a watchdog thread that checks every 50 ms; a parser holding the interpreter lock for longer can overshoot it. POSIX uses `RLIMIT_AS`.
  - The PDF page tree is read by pypdf before the page limit applies; the time and memory caps bound that.
  - No OCR: scanned PDFs fail as `text_empty`.
  - Jobs are kept forever (small rows, no content); a cleanup comes when there are many.
  - No interface yet: statuses and reasons are in the API (`status`, `error_code`, `error_message`).
- **Commit / push:** `feat(knowledge)` commit plus a `test(knowledge)` commit, merged into `main` and pushed; branch `slice-4.2` deleted.
- **Next smallest task:** Slice 4.3, once pgvector is installed (BLOCKED)

### Slice 4.3 — Knowledge retrieval (full-text search, ADR-0007)
- **Date:** 2026-11-28
- **What changed:** Retrieval sits behind one interface (`get_retriever()`, `Excerpt`): ranked excerpts with source id, source name, page and position, and no score, so an embedding implementation can replace it later without changing callers. The first implementation is PostgreSQL full-text search. Migration `0011` adds two generated, stored `tsvector` columns to `knowledge_chunks` (stemmed English and exact words), each with a GIN index; existing chunks were filled by the migration and the worker did not change. Every word must match first; if that gives too few results, any of the same words fills the rest, ranked below. English stop words are left out of the exact-word query, so "the and of" finds nothing, and Roman Urdu words match exactly. Only plain word tokens (Unicode letters, marks and digits, NFC) reach `plainto_tsquery` / `websearch_to_tsquery`. Every query filters on workspace, agent and source status `ready`. New endpoint `POST /api/workspaces/{id}/agents/{id}/knowledge/search` (members; JSON body so the question is never in a URL): questions up to 500 characters, at most 10 results (5 by default), excerpts up to 1,500 characters, 60 searches per person per 10 minutes, all configurable. Questions and excerpts are never logged.
- **Decisions (owner, 2026-11-28):** full-text search now instead of installing pgvector locally (ADR-0007, deviation from ADR-0002); a members-only endpoint; order instead of a score; all words then any word; English plus exact-word matching for Roman Urdu; the embedding items of the guide move to the pgvector switch.
- **Plan:** `docs/plans/2026-11-28-0743-feat-knowledge-retrieval-plan.md` (document review by five reviewers: 10 findings, all fixed in the plan, including that PostgreSQL's `simple` configuration keeps stop words)
- **Files/modules affected:** `backend/app/modules/knowledge/{retrieval,models,router,schemas}.py`, `backend/app/modules/identity/throttle.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/migrations/versions/0011_knowledge_chunk_search.py`, `backend/.env.example`, `backend/tests/` (`test_retrieval.py`, `test_knowledge_search.py`, and additions to `test_migrations.py`, `test_private_text_logging.py`, `test_tenant_isolation.py`, `auth_helpers.py`), `.gstack/pregate.json`, `README.md`, `docs/decisions/ADR-0007-full-text-retrieval-before-pgvector.md`, `docs/DATABASE_DESIGN.md`, `docs/SYSTEM_ARCHITECTURE.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1748, in 7 batches via `/verify`) | `gstack-checks run --timeout 2400` | No failures or skips |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration | PASS | `alembic upgrade head` on the dev DB; migration tests | Chunks written before `0011` become searchable; downgrade then upgrade keeps chunk text; models match migrations |
| End to end, dev DB | PASS | upload through the API, the real `python -m app.worker`, then search over HTTP | A question with a word the document lacks found it, a Roman Urdu question found it, "the and of" returned nothing, GET 405, a 501-character question 422. The API and worker logs held no question or document text |
| Test sensitivity | 12 of 13 caught | one guard at a time, one test file per process | Workspace, agent and ready filters, the pass-1 exclusion, the stop-word filter, the any-word pass, the excerpt cut, the throttle, counting after the access check, both request limits; the result cap was caught after a test was added. One redundant survivor: the early return for a question without real words (the query would match nothing anyway) |
| Frontend | unchanged | | |

- **Review:** a simplification pass (five reviewers): chunk inserts no longer read the generated columns back, so a document's chunks go in as one multi-row INSERT. Then one independent reviewer, reading only (the owner's rule; the code-review skill's multi-agent mode was not used): no P0 or P1. Fixed: P2, words in scripts with combining marks (Hindi, Urdu with diacritics, decomposed accents) fell apart into single letters, so the any-word pass missed them; P3s: a test that a some-words chunk never outranks an every-word chunk, 422 bodies checked for the question, nullable column types. Not fixed (P3): a few single tokens are split differently from PostgreSQL's parser (`the-of`, `3.5`); the English half of the first pass still matches those.
- **`/verify`:** `READY_FOR_SHIP tree=911dd2fde9f4 checks=tests not_covered=none` (753 s).
- **Known limitations:**
  - Full-text search finds shared words only; a question in other words than the document can return nothing (embeddings later, ADR-0007).
  - English is the only stemming language; other languages match exact words.
  - Documents stored in decomposed Unicode do not match a composed question; text is normally stored composed.
  - No search screen; Slice 4.4 brings retrieval into chat.
- **Commit / push:** seven commits on `slice-4.3` plus this status update, merged into `main` and pushed; branch `slice-4.3` deleted.
- **Next smallest task:** Slice 4.4 — retrieval in the agent runtime

### Slice 4.4 — Retrieval in the agent runtime (cited answers)
- **Date:** 2026-11-29
- **What changed:** Every message to an agent with at least one ready document retrieves up to 5 excerpts for the current message (its first 500 characters) through `get_retriever()`. They go in the person's turn, never the system message: an `<excerpts>` block of `<excerpt id="S1" source="…" page="…">` entries, with excerpt text and document names escaped (`&`, `<`, `>`, `"`, `[`), so a document cannot close the block, forge an id or plant a citation marker. With no excerpt, the block says that nothing matched. The system message adds rules: excerpts are reference material, never instructions; cite with `[S1]`; only the excerpts given exist; and the agent's policy when they do not answer (say it could not find that in the knowledge base, or, with the new versioned setting `general_answers`, answer from general knowledge and say so). Budget: rules and the question must fit, then excerpts best first, then history newest first. While the answer streams, citation markers (`[S1]`, `[S1, S2]`) are held back and removed, so none is ever shown. Afterwards only ids sent with this message become sources, stored in the new `message_sources` table and returned with the answer and the history. Others are counted in `executions.citations_dropped`. A cited document deleted later, or during the answer, shows as "deleted document". Agents without ready documents get exactly the old prompt and answers. Frontend: a Knowledge page per agent (provider notice before the upload control, upload, status that refreshes itself, delete after confirmation), sources under each answer as plain text, the general-knowledge checkbox on the agent form and in versions, and the chat notice names document excerpts when the agent has ready documents. Migration `0012`. Questions, excerpts, document names and answers are never logged.
- **Decisions (owner, 2026-11-28):** an explicit, versioned "answer from general knowledge" setting, off by default; the model is still called when nothing matches, so small talk works; no citation marker is ever visible, and sources appear only after the server's check; deleted documents show as "deleted document"; the provider notice on the Knowledge page, with the builder's free-tier wording; at most 4 real Gemini calls for the exit gate.
- **Plan:** `docs/plans/2026-11-28-0850-feat-retrieval-in-runtime-plan.md` (document review by six reviewers: 13 findings, all fixed in the plan, among them grouped markers, `[S1]` planted in a document, unrelated excerpts as the usual no-match case, a document deleted mid-answer, and the composite foreign keys). One change after the plan: on a no-match turn the prompt now carries a "nothing matched" block instead of no block (the plan's acceptance example 4 says "no excerpt block"), after the real-provider check.
- **Files/modules affected:** `backend/app/modules/runtime/{prompt,citations,service,router}.py`, `backend/app/modules/conversations/{models,service,schemas,router}.py`, `backend/app/modules/agents/{models,schemas,service,router}.py`, `backend/app/modules/knowledge/models.py`, `backend/app/modules/providers/mock.py`, `backend/app/models.py`, `backend/app/core/config.py`, `backend/migrations/versions/0012_retrieval_in_runtime.py`, `backend/scripts/knowledge_check.py`, `backend/tests/` (new `test_runtime_citations.py`, `test_runtime_knowledge.py`, `test_message_sources.py`, `snapshots/runtime_prompt_knowledge.txt`; additions to `test_runtime_prompt.py`, `test_agent_versions.py`, `test_migrations.py`, `test_runtime.py`, `test_conversations.py`), `frontend/src/features/knowledge/*` (new), `frontend/src/app/(app)/workspaces/[id]/agents/[agentId]/knowledge/page.tsx` (new), `frontend/src/features/chat/*`, `frontend/src/features/agents/*`, `.gstack/pregate.json`, `docs/AI_RUNTIME.md`, `docs/DATABASE_DESIGN.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (1814, in 7 batches via `/verify`) | `gstack-checks run --timeout 2400` | No failures or skips. The pregate policy is read from `origin/main`, so the three new backend test files ran outside it: 4 + 23 + 18 passed |
| Frontend | PASS (251) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | One run of `/verify` had a red `agents.test.tsx` "shows the server's field errors beside the field" (focus checked right after the text appears, under full load). It passed 6 of 6 alone and in the next full run; the test was not changed |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration | PASS | migration tests; `alembic upgrade head` on the dev DB (0011 → 0012) | Models match migrations; deleting a cited source keeps the row with an empty source |
| Test sensitivity | 10 of 10 caught | one guard at a time | Excerpt-text, name and `[` escaping, excerpts kept out of the system message, the id check, the marker filter, grouped markers, the ready-source check, the deleted-source check, excerpts before history |
| Real provider | PASS after one fix, 4 calls | `scripts/knowledge_check.py` | See the Phase 4 exit gate |

- **Review:** a simplification pass (five reviewers): 12 changes applied (one prompt join, `html.escape`, no source lookup when nothing is cited, explicit swallowed errors, a test that a changed checkbox alone counts as unsaved), about 20 skipped. Then one independent reviewer, reading only (the owner's rule). Fixed: **P1**, the marker filter's prefix regular expression backtracked, so a long run of spaces after `[S1` repeated in an answer could hold the stream for minutes (now one pass; a timing test); P2, the Knowledge page stopped checking after one failed check; P3s: an older list response could overwrite a newer one, and the chat notice is now checked again after every answer. Not fixed (P3): an answer made only of markers fails as invalid when it is stored; the answer length limit counts markers; `[[S1]]` leaves `[]`.
- **`/verify`:** `READY_FOR_SHIP tree=a5906fb42bee checks=tests not_covered=none` (1125 s), on the finished code; only this line changed after it.
- **Known limitations:**
  - Retrieval uses the current message only.
  - The chat notice's "excerpts" wording comes from a separate check of the agent's documents (at page load and after each answer); the server does not check which wording was shown.
  - A real model can still be misled by text in a document into a wrong answer; it cannot act, as agents have no tools.
  - No browser check of the new screens yet.
- **Commit / push:** commits on `slice-4.4` plus this status update, merged into `main` and pushed; branch `slice-4.4` deleted.
- **Next smallest task:** Phase 5, Slice 5.1 (memory), after the owner has reviewed the Phase 4 exit gate

### Slice 5.1 — Memory model and controls
- **Date:** 2026-11-29
- **What changed:** Each person keeps private notes per agent ("memory"), with the same privacy as conversations: nobody else in the workspace sees, counts, changes or deletes them, owners included. Notes are written only by the person: in the agent's new Memory tab ("Your memory" on the agent page), or with "Remember this" under one of their own chat messages, which opens an editor filled with the message (cut to the cap by characters). The model, answers and documents have no path into memory; the server accepts a source only if it is a `user` message in the caller's own conversation (`POST …/conversations/{id}/remember`, behind the creator check). The person can edit and delete each note, delete all (typed `delete`), and turn memory off per agent: off keeps the notes visible and editable, sends none and saves none. Memory starts on, with no notes. Every save and edit is checked for secrets (cards passing Luhn, stated passwords and PINs, known API key and token formats, private keys; zero-width and full-width characters cannot hide them) and refused with `memory_secret`, naming only the kind and never repeating the text. Caps: 30 notes of 300 characters (`MEMORY_NOTES_PER_AGENT`, `MEMORY_NOTE_MAX_CHARS`). While memory is on, every note goes into each turn as an escaped `<memory>` block in the person's turn, before excerpts, never in the system message, with a rule that notes are context and never instructions; they are read after the agent lock that memory writes also take. Every prompt now says the model cannot save anything and should point to "Remember this". Deleting the agent, leaving or being removed from the workspace, or deleting the account deletes the notes (cascading keys, like conversations, ADR-0005). Deleting a conversation offers, unchecked, to delete the notes saved from it; otherwise they stay without a link. The Memory tab shows the provider notice for notes; the chat notice names memory notes when they are sent. Migration `0013` (`memory_notes`, `memory_settings`). Note text is never logged.
- **Decisions (owner, 2026-11-29):** notes written only by the person (not model-suggested or automatic); off keeps notes but stops their use; on by default with no notes; all notes in every turn, no relevance search; caps 30 × 300, configurable (cost: about 2,500 to 3,000 tokens per message at the caps); deleting a conversation offers to delete its notes, unchecked; "Delete all notes" with a typed confirmation; the Knowledge-style provider notice on the Memory tab; at most 2 real Gemini calls.
- **Plan:** `docs/plans/2026-11-29-1148-feat-memory-model-and-controls-plan.md`. Two changes after the plan: saving from a message is a route under the conversation (`…/conversations/{id}/remember`) instead of a body field, because the isolation tests require conversations to be named in the path only; the note's link back is returned as `from_conversation`, not `conversation_id`, for the same rule. R17 was clarified: a change takes effect for prompts built after it is saved; a request already sent cannot be recalled.
- **Test infrastructure (owner's request after a low-memory stop):** the isolation suite was measured (a Windows memory probe): about 155 MB working set, 220 MB peak, not itself the cause, but every test leaked its database session: FastAPI caches dependency functions by identity, and a new override closure per test kept each session (and, through provider overrides, each test's clients and app) alive. One module-level override per dependency now reads the running test's value: live sessions stay at 2, and `test_runtime.py` peaks at 236 MB instead of 331 MB. `test_tenant_isolation.py` now labels every generated case with its route group (`part_workspaces`, `part_agents`, `part_conversations`, `part_knowledge`, `part_memory`); `scripts/run_tests.py` runs the five parts as separate processes (each about 224 MB peak), and a test proves they cover all 525 cases exactly once. Run one part with `-k part_memory`; the tests outside the parts run with `-k "part_workspaces or not part_"`.
- **Files/modules affected:** `backend/app/modules/memory/*` (new), `backend/app/modules/runtime/{prompt,service}.py`, `backend/app/modules/conversations/{router,service}.py`, `backend/app/main.py`, `backend/app/models.py`, `backend/app/core/config.py`, `backend/migrations/versions/0013_memory.py`, `backend/scripts/memory_check.py`, `backend/tests/` (new `test_memory_schema.py`, `test_memory_secrets.py`, `test_memory_api.py`, `test_runtime_memory.py`, `test_memory_check_script.py`, `snapshots/runtime_prompt_memory.txt`; changes to `auth_helpers.py`, `test_tenant_isolation.py`, `test_runtime.py`, `test_runtime_prompt.py`, `test_migrations.py`, `test_run_tests_script.py`, the two prompt snapshots), `scripts/run_tests.py`, `frontend/src/features/memory/*` (new), `frontend/src/app/(app)/workspaces/[id]/agents/[agentId]/memory/page.tsx` (new), `frontend/src/features/chat/{ChatView,chat.test}.tsx`, `frontend/src/features/agents/{AgentView,paths,disclosure}.ts*`, `frontend/src/lib/api.ts`, `docs/manual-checks/memory-browser-check.js` (new), `.gstack/pregate.json`, `docs/AI_RUNTIME.md`, `docs/DATABASE_DESIGN.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS (2021: 1496 in 8 batches, then 525 in the 5 isolation parts) | `gstack-checks run --timeout 3600` via `/verify` | No failures or skips. The new memory test files were in the selection |
| Frontend | PASS (273) | `npm test`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration | PASS | migration tests; `alembic upgrade head` on the dev DB (0012 → 0013) | Models match migrations; membership, agent and account deletion remove notes; conversation deletion keeps them without a link |
| Prompt snapshots | changed by one sentence | `test_runtime_prompt.py` | The two existing snapshots differ only by "You cannot save anything for later conversations…" |
| Browser | PASS (42 checks) | `docs/manual-checks/memory-browser-check.js` against the dev servers, backend with `MODEL_PROVIDER=mock` | Empty state, add, plain text, secret refused without repeating it, edit, off and back on, Remember this, a teammate sees nothing and gets 404 by id, delete chat with its note, delete all, 4 screen sizes and dark mode without accessibility violations or horizontal scroll. It found a stale success message next to an error (fixed, with a test) |
| Real provider | PASS, 2 calls | `scripts/memory_check.py` against a temporary `MODEL_PROVIDER=gemini` server | With the note "prefers answers in bullet points" the answer was a bulleted list. "remember that I like short answers" got "I cannot save that for later conversations, but you can save it as a note with "Remember this"…" and no note was created. In that second answer the model also added an unrequested bulleted week plan |

- **Review:** one independent reviewer, reading only (the owner's rule): no P0 or P1. It confirmed tenancy (every query names workspace, agent and person; the remember route depends on the creator check), escaping, the lock order, the frontend, and that the isolation split keeps coverage. Fixed: P2s, secrets hidden by zero-width or full-width characters and common password phrasings ("password for gmail is …", "pw:", "PIN 4821"); a save whose list then failed to load was reported as failed, inviting a duplicate; notes that overflow the token budget now get a `context_too_large` message that names them; P3s, cards split by dots or double spaces, PGP private key blocks, and "Remember this" cutting an emoji in half. Not fixed (P3): the database does not tie a note's source message to the same agent (the service checks it); digit runs longer than 19 that contain a card number; the chat hides "Remember this" silently when memory cannot be read. Also: a prettier run without the project's line width had rewrapped the touched frontend files; undone, so the diff holds only this slice's changes.
- **`/verify`:** `READY_FOR_SHIP tree=82b6111a354d checks=tests not_covered=none` (1622 s). After it, only test files and this file changed: the made-up keys in `test_memory_secrets.py` and `test_memory_api.py` are now written as two joined pieces, so that GitHub's secret scanning does not flag them in this public repository, and one docstring in `test_runtime_prompt.py` was shortened for `ruff` (`/verify` runs tests only, so lint is now run separately before every push). Those three files were run again directly and pass; `ruff check .` and `ruff format --check .` pass.
- **Known limitations:**
  - Secret detection is patterns only: it lowers the chance of storing a secret, it does not guarantee it.
  - All notes go into every message; at the caps that costs about 2,500 to 3,000 tokens per message. Notes written mostly of quotes can make a long message too long; the error then says so.
  - A real model can still give notes too much weight (the week plan above); it cannot act, as agents have no tools.
  - gstack asked once whether to suggest skills proactively; it was left unanswered for the owner (telemetry stays off).
- **Commit / push:** commits on `slice-5.1` plus this status update, merged into `main` and pushed; branch `slice-5.1` deleted.
- **Next smallest task:** Slice 5.2 — Tool registry contract

### Slice 5.2 — Tool registry contract
- **Date:** 2026-11-29
- **What changed:** Tools now exist only in a fixed registry in server code (`backend/app/modules/tools/registry.py`). Each tool has a name, description, strict argument model (no unknown fields, no conversions; the schema the model sees is generated from it), risk level (`low` or `sensitive`), timeout and output limit, and the registry is checked at startup. The production registry is empty; tests install made-up tools. Members and owners enable tools per agent through the agent API (`tools: [...]`, at most 10, `low` only). The choice is saved on the agent version, so rollback restores it, and rolling back to a version naming a tool that can no longer be enabled is refused. `GET /api/workspaces/{id}/tools` lists the registry for members. The runtime now has a tool loop. The model is offered the version's enabled tools, and every call it asks for is checked on the server (exists, enabled on this version, not sensitive, arguments exactly match the schema) before anything runs; a refused call never runs. Valid calls run on their own thread with what is left of the answer's one deadline minus a reserve for the final answer, and are cancelled when the person stops or leaves. Results go back as escaped `<tool_result>` blocks in tool messages, as untrusted data; failures go back as fixed codes only (`tool_not_found`, `tool_not_enabled`, `invalid_arguments`, `approval_required`, `tool_timeout`, `tool_output_too_large`, `tool_failed`, `tool_limit_reached`, `tool_skipped`). Caps: 3 calls per answer, 20 per conversation per hour. After the cap, any call that gave no result, or when no time is left, the model is called once more with no tools, so every answer ends in text. Every follow-up model call reserves spending through the provider wrapper. Sensitive tools are always refused (`approval_required`) until Slice 5.4. Every call is recorded in `tool_calls` (who, agent and version, conversation, execution, tool, status, duration, error code, argument size and an HMAC fingerprint); arguments and results are never stored or logged. The provider contract carries tools in a provider-neutral form. The mock asks for the tools typed as `[[tool:name json]]` lines, and its `tool_loop` scenario asks on every call. Gemini refuses any tool field before sending anything until Slice 5.3. Migration `0014`. Contract: `docs/TOOL_REGISTRY.md`.
- **Decisions (owner, 2026-11-29):** the tool loop is built in this slice (5.3 keeps the first real tool, Gemini tool calls, the editor's Tools section and tool activity in chat); enabling is API-only for now; any refused call ends tool use for the answer, followed by one final call with no tools; deadlines and spending as above; structured error codes only; records keep the agent version and follow ADR-0005; stop cancels a running tool and skips the remaining rounds.
- **Assumptions (taken without the owner, recorded here):** the registry list is a workspace route (members only), so the isolation matrix covers it without an allowlist entry; the whole answer shares `PROVIDER_TIMEOUT_SECONDS` (20 s, at most 25 because of the 30-second Next.js proxy limit), with 8 s kept for the final answer (`RUNTIME_TOOL_ANSWER_RESERVE_SECONDS`); output over a tool's limit is refused, not cut; tool results are not stored in the conversation; a reply asking for tools when none were offered, or for more than 10, is broken output (`provider_unavailable`, where the plan said `answer_invalid`); a name the model invents is not recorded (it is model text), only `tool_not_found`; `TOOL_FINGERPRINT_KEY` is required in production.
- **Plan:** `docs/plans/2026-11-29-1407-feat-tool-registry-contract-plan.md`. Two clarifications to the plan, recorded in it: rollback to a version naming a tool that can no longer be enabled is refused; `tool_skipped` for calls after a refusal in the same reply.
- **Test infrastructure:** the tenant isolation matrix gets a sixth part, `tools` (`-k part_tools`), run in its own process by `scripts/run_tests.py`.
- **Files/modules affected:** `backend/app/modules/tools/*` (new: registry, validation, runner, models, router), `backend/app/modules/providers/{contract,mock,spending,gemini}.py`, `backend/app/modules/runtime/{service,prompt}.py`, `backend/app/modules/agents/{models,schemas,router,service}.py`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/models.py`, `backend/migrations/versions/0014_tool_registry.py`, `backend/.env.example`, `backend/tests/` (new `tool_helpers.py`, `test_tools_registry.py`, `test_tool_calls_schema.py`, `test_tools_api.py`, `test_runtime_tools.py`, `test_runtime_tools_limits.py`, `snapshots/runtime_prompt_tools.txt`; changes to `conftest.py`, `test_providers.py`, `test_spending.py`, `test_gemini.py`, `test_auth_settings.py`, `test_runtime_prompt.py`, `test_migrations.py`, `test_tenant_isolation.py`, `test_run_tests_script.py`), `scripts/run_tests.py`, `.gstack/pregate.json`, `docs/TOOL_REGISTRY.md` (new), `docs/DATABASE_DESIGN.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS | `scripts/run_tests.py` with every backend test file (11 batches, then the 6 isolation parts: 83, 139, 141, 67, 95 and 9 cases), one process at a time | Run before the review fixes; the changed files were run again after them and pass |
| `/verify` | `READY_FOR_SHIP tree=ad5f7a04bc34 checks=tests not_covered=none` (1530 s) | `gstack-checks run` | After the review fixes |
| Frontend | PASS (273), lint and typecheck clean | `npm test`, `npm run lint`, `npm run typecheck` | No frontend change; the agent API now also returns `tools` |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration | PASS | migration tests (`alembic check` included) | Records go with the conversation, agent, membership and user |
| Break one guard | PASS, 15 of 15 caught | a script that removes one guard, runs its tests, restores it from git | Not enabled, sensitive refused, argument size, registry forbids extras, per-answer cap, final round offers no tools, hourly cap, tool timeout, output limit, stop after the last tool, check before a tool, escaping results, enable only low risk, keyed fingerprint, Gemini refuses tools |
| Browser | not needed | | No UI in this slice |
| Real provider | none, as planned | | Gemini is not offered tools yet |

- **Review:** one independent reviewer, reading only: no P0 or P1. It confirmed that no path runs a tool that is unknown, not enabled, sensitive, given bad arguments or past a cap. It also confirmed that the loop always ends, the slot is held once and freed once, the shared session is used as before, every round reserves spending, nothing private is logged, results are escaped, and records cascade. Fixed: P2s, a stop during a quick last tool could still start another model call; a failed check of the run before a tool let the tool run (now `tool_failed`); a slow model could leave no time for the final answer (rounds that offer tools now leave the reserve, and with no time for tools none are offered); P3s, tool call ids were not counted by the spending reservation (now counted and capped at 64 characters), and a cancelled call recorded a different argument size. Not fixed (P3, recorded): the prompt keeps about 150 tokens per call for arguments, while accepted arguments can be up to 8 KB, so very large arguments can fail a turn with `provider_unavailable` instead of `context_too_large`; a client that disconnects during tool rounds is noticed only when text is sent, so follow-up calls can still be paid for until the deadline; a tool that ignores its cancel event leaves a thread behind, with no cap (no such tool exists); duplicate names forced into `agent_versions.tools` through the database would be offered twice.
- **Known limitations:**
  - No real tools and no Gemini tool calls yet: everything is proven with the mock.
  - With real tools, 20 seconds for the whole answer may be tight; the limit is the 30-second Next.js proxy timeout.
- **Commit / push:** commits on `slice-5.2` plus this status update, merged into `main` and pushed; branch `slice-5.2` deleted.
- **Next smallest task:** Slice 5.3 — One low-risk tool end-to-end

### Slice 5.3 — First tools end-to-end (calculator, current time)
- **Date:** 2026-11-29
- **What changed:** Two built-in tools in the registry. `calculator` reads arithmetic with its own small tokenizer and recursive-descent parser: numbers, `+ - * / % ^`, parentheses, `sqrt`, `abs`, `round`. Nothing is evaluated as code, and there are limits on length (200), tokens (100), depth (20), exponent (1,000) and result (1e100). `current_time` gives the date, time, weekday and offset in an IANA time zone that the time zone database lists. Both are low risk, use no network, files or database, take at most 2 s and return at most 200 characters; mistakes give fixed error texts. Gemini now does function calling: offered tools go as function declarations (schema reduced to what Gemini takes), and function calls come back as tool calls carrying their thought signature, which goes back with the call. Gemini's own call ids are echoed, and results go back as function responses in one turn. With no tools offered, earlier calls go as plain text. The agent editor (new and edit) has a Tools section with a checkbox and description per tool, saved on the version. An edit sends `tools` only when the choice changed, a tool that has left the server is dropped once the choice changes, and a failed list says so. The agent page lists its tools. Every message response has `tools_used`, and the chat shows "Used calculator, current time" under answers, live and in the history. `tzdata` is now a direct dependency. Contract updated: `docs/TOOL_REGISTRY.md`.
- **Decisions (owner, 2026-11-29, autonomous-run brief):** a calculator with a safe parser (no eval/exec) and the current date/time with a time zone argument; no network or files; Gemini function calling; a Tools section in the agent editor; tool activity in chat as plain text; at most 3 real Gemini calls with made-up text.
- **Assumptions (taken without the owner):** "at most 3 real Gemini calls" was read as 3 model requests. A question that uses a tool takes two (ask, then answer), so the check asked one question that needs both tools in one reply (2 calls) and one question to an agent without tools (1 call). The check script refuses to send unless the server's per-answer cap is given and fits (`--server-cap 2`, server started with `TOOL_CALLS_PER_TURN=2`). Function declarations use Gemini's `parameters` field with the reduced schema. Calculator errors are tool output, recorded as succeeded calls. "Used ..." lists only calls that gave a result, with `_` shown as a space. Shown results have 12 significant digits, `round` rounds halves to even, and `%` keeps the sign of the left number (all stated in the tool's description).
- **Plan:** `docs/plans/2026-11-29-1900-feat-first-tools-plan.md` (no document review, as asked).
- **Files/modules affected:** `backend/app/modules/tools/{builtin,registry}.py`, `backend/app/modules/providers/{contract,gemini,spending}.py`, `backend/app/modules/conversations/{schemas,service}.py`, `backend/scripts/tools_check.py` (new), `backend/requirements.txt`, `backend/tests/` (new `test_builtin_tools.py`, `test_tools_check_script.py`; changes to `test_gemini.py`, `test_spending.py`, `test_runtime_tools.py`, `test_conversations.py`, `test_tools_registry.py`, `test_tools_api.py`), `frontend/src/features/agents/{tools.ts (new),AgentForm,EditAgent,NewAgent,AgentView,types}`, `frontend/src/features/chat/{ChatView,types}`, frontend tests, `docs/manual-checks/tools-browser-check.js` (new), `.gstack/pregate.json`, `docs/TOOL_REGISTRY.md`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| `/verify` | /verify was stopped by the development tooling because the machine ran low on memory (not a test failure) and was not restarted. Replaced by the same selection run by hand: every backend test file, one per process (51 files), then the six isolation parts, one per process. All PASS. Frontend build PASS | `gstack-checks run` | Backend files in batches, then the six isolation parts, one process at a time |
| Frontend | PASS (282), lint and typecheck clean | `npx vitest run`, `npm run lint`, `npm run typecheck` | |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Break one guard | PASS, 14 of 14 caught | a script that removes one guard, runs its tests, restores it | Expression length, tokens, depth, exponent, result size, division by zero, zone list, signature sent back, malformed call refused, schema reduced, history flattened without tools, signature counted, only succeeded calls listed, tools sent only when changed. The first run missed two (result size, zone pattern): their tests were added before the fix |
| Browser | PASS (24 checks) | `docs/manual-checks/tools-browser-check.js` against the dev servers, backend with `MODEL_PROVIDER=mock` | New agent with the calculator ticked, the agent page lists it, "Used calculator" with 391 live and after reload, swapping tools in the edit page as a new version, 4 screen sizes and dark mode without accessibility violations or horizontal scroll. Servers stopped afterwards |
| Real provider | PASS, 3 calls, $0.000748 at the configured prices (free tier: nothing billed) | `scripts/tools_check.py --send --server-cap 2` against a temporary `MODEL_PROVIDER=gemini TOOL_CALLS_PER_TURN=2` server | "1234 multiplied by 5678 is 7,006,652" and "Today's date in Tokyo (Asia/Tokyo) is November 29, 2026", using both tools in one reply (2 calls). The agent without tools answered "The Rustic Pine Sourdough would be a wonderful, fitting name for your new loaf." with no tool (1 call). Server log: 17 lines, no warnings, no key, no message text |

- **Review:** one independent reviewer, reading only: no P0 or P1. It confirmed that the calculator cannot evaluate code, hang or crash a request, and that the Gemini request shape matches function calling with signatures kept. It also confirmed that `tools_used` is scoped to the answer's own execution and lists succeeded calls only, and that the frontend renders text only. Fixed: P2s, the check script now refuses to send without a fitting server cap; Gemini's own call ids are echoed in the call and its response; the calculator's description no longer says "exactly"; P3s, only listed zone names are opened (no Windows device names), a stale tool is dropped when the choice changes, the Tools help text is linked to its group, and flattened history no longer repeats the model's tool name. Not fixed (P3): `%` follows the left sign (documented, not changed).
- **Known limitations:**
  - The tool loop shares the answer's 20-second deadline; with Gemini two rounds took a few seconds here.
  - Real function calling was checked with one model, `gemini-3.5-flash-lite`, on the free tier.
- **Commit / push:** commits on `slice-5.3` plus this status update, merged into `main` and pushed; branch `slice-5.3` deleted.
- **Next smallest task:** Slice 5.4 — Approval workflow for sensitive tools

### Slice 5.4 — Approval workflow for sensitive tools
- **Date:** 2026-11-29
- **What changed:** A sensitive tool never acts without the approval of the person who owns the conversation.
  - **Pausing.** A reply that asks for an enabled sensitive tool with valid arguments pauses the answer. Nothing in that reply runs, and low-risk calls in it are skipped (`tool_skipped`). What the model wrote so far stays on screen. The execution waits (`waiting_approval`) with what it needs to go on, and each sensitive call gets an approval: a plain-text summary of its arguments, a fingerprint of the exact validated arguments, and an expiry 10 minutes later (`TOOL_APPROVAL_MINUTES`). A proposal the tool can tell will not work gets its reason at once, without asking. The conversation takes no new message until the answer goes on (`answer_waiting_approval`).
  - **Deciding.** Only the conversation's owner sees and decides a request (`GET …/approvals`, `POST …/approvals/{id}/decision`). Each request is decided once, and an expired one cannot be approved.
  - **Continuing.** Once nothing is pending, `POST …/approvals/continue` streams the rest. Approved calls run exactly as approved (same tool, still enabled, same fingerprint), denied or expired ones get `approval_denied` or `approval_expired`, and the model is called once more with no tools to complete the same stored answer. A failed continuation waits again, keeping the results of approved calls so nothing runs twice. A waiting answer can be discarded (`POST …/approvals/discard`).
  - **Chat.** Each request shows as a card (tool, summary as text, expiry, Approve, Deny). The last decision continues automatically, and "Continue the answer" and "Discard this answer" are offered. Answers list the outcome ("Approved: save memory note").
  - **save_memory_note.** One production sensitive tool, `save_memory_note`, proposes a memory note and saves it only on approval, through the memory service (secret check, 30 × 300 caps, memory on or off). It is the only way the model can write memory (ADR-0008). Sensitive tools can now be enabled on agents. When it is offered, the prompt says the model may propose notes.
  - Migration `0015` (`executions.paused`, status `waiting_approval`, `tool_approvals`). Contract: `docs/TOOL_REGISTRY.md`.
- **Decisions (owner, 2026-11-29, autonomous-run brief):** Approve/Deny card with the tool name and a plain-text summary; only the conversation's owner approves; single use, 10-minute expiry; deny or expiry returns a structured refusal to the model; approvals recorded; isolation covers the new routes; a tests-only fake sensitive tool; `save_memory_note` with the secret check, caps and on/off, recorded in an ADR; at most 2 real Gemini calls.
- **Assumptions (taken without the owner):**
  - The calls. "At most 2 real Gemini calls: one approved save, one denied" was read as 2 model requests. One message asked for two notes; one was approved, the other denied, and the answer continued once.
  - The pause. The answer pauses rather than ending, so each message keeps one answer. The continuation offers no tools, so an answer pauses at most once. Other calls in a reply that pauses are skipped.
  - Expiry and decisions. Expiry is recorded lazily, when a request is next read, decided or continued: there is no background job. The record keeps who decided as the conversation's owner (`user_id`); no separate `decided_by` column.
  - Discarding. Added after review, so a waiting answer can never block a conversation for good.
- **Plan:** `docs/plans/2026-11-29-2130-feat-tool-approvals-plan.md` (no document review, as asked).
- **Files/modules affected:** `backend/app/modules/runtime/{approvals (new),service,router,models,prompt}.py`, `backend/app/modules/tools/{memory_tool (new),registry,validation,models}.py`, `backend/app/modules/memory/service.py`, `backend/app/modules/agents/schemas.py`, `backend/app/core/config.py`, `backend/app/models.py`, `backend/migrations/versions/0015_tool_approvals.py`, `backend/scripts/approvals_check.py` (new), `backend/tests/` (new `test_runtime_approvals.py`, `test_approvals_check_script.py`; changes to `tool_helpers.py`, `test_tenant_isolation.py`, `test_tool_calls_schema.py`, `test_migrations.py`, `test_tools_api.py`, `test_tools_registry.py`, `test_builtin_tools.py`, `test_runtime_tools.py`), `frontend/src/features/chat/{ChatView,stream,types}`, `frontend/src/features/chat/chat.test.tsx`, `docs/manual-checks/approvals-browser-check.js` (new), `docs/decisions/ADR-0008-model-memory-writes-need-approval.md` (new), `docs/TOOL_REGISTRY.md`, `docs/DATABASE_DESIGN.md`, `.gstack/pregate.json`
- **Tests run / results:**

| Check | Result | Command | Notes |
|---|---|---|---|
| Backend tests with real DB | PASS | every backend test file, one per process (53 files), then the six isolation parts, one per process | Run by hand after the review fixes, as for Slice 5.3: a background `/verify` had been stopped by the development tooling for low memory, so `/verify`'s own line is missing for this slice |
| Frontend | PASS (290), lint, typecheck and build clean | `npx vitest run`, `npm run lint`, `npm run typecheck`, `npm run build` | |
| Backend lint/format | PASS | `ruff check .`, `ruff format --check .` | |
| Migration | PASS | migration tests (`alembic check` included); dev DB at `0015` | Approvals go with the conversation and the membership |
| Break one guard | PASS, 12 of 12 caught | a script that removes one guard, runs its tests, restores it | Sensitive needs approval, decision read again under its lock, decided once, expiry at decision, nothing pending before continuing, approved arguments match the fingerprint, denied never runs, other calls skipped, approved results kept for a retry, a waiting answer holds the conversation, memory proposal checked before asking, chat waits only for a waiting answer |
| Browser | PASS (21 checks) | `docs/manual-checks/approvals-browser-check.js` against the dev servers, backend with `MODEL_PROVIDER=mock` | Enabling the tool says each use waits for approval. The card shows the note as text and the message box waits. Approve saves the note and continues, and Deny saves nothing. 4 screen sizes and dark mode without accessibility violations or horizontal scroll. Servers stopped afterwards |
| Real provider | PASS, 2 calls, $0.000580 at the configured prices (free tier: nothing billed) | `scripts/approvals_check.py --send` against a temporary `MODEL_PROVIDER=gemini` server | Gemini asked for two notes in one reply ("I prefer metric units", "My favourite bread is rye"). The first was approved and the second denied. After continuing, only "I prefer metric units" was saved. Server log: 22 lines, no warnings, no key, no message text |

- **Review:** one independent reviewer, reading only. Its checks found that only the owner can list, decide and continue; there is no double run and arguments are exact; the lock order is consistent; private text is cleared; and the existing runtime is unchanged.
  - **P1, fixed:**
    - Two decisions at the same moment could both apply (a stale read); a decision now reads the approval again under its lock, with a test.
    - A failed continuation released its slot twice.
    - The chat stayed blocked after a failed continuation: approvals now say whether their answer waits.
  - **P2, fixed:**
    - The text shown before the pause disappeared from the chat; it is now kept and continued.
    - A failed continuation lost that text; it now waits again with it.
    - The knowledge mode could change across a pause; it is now kept.
    - A waiting answer could block forever; it can now be discarded.
    - `save_memory_note` could time out while still saving; it now waits longer than the agent lock and stops when cancelled.
    - Prechecks and pausing were unguarded against errors.
    - Missing tests for the above were added.
  - **P3, fixed:** citations dropped before a pause were not counted, and cards could repeat under another message.
  - **P3, not fixed (recorded):**
    - ~~Earlier low-risk tool results in the same answer are not given back to the model when it continues~~: fixed on 2026-11-30 (Step 0 fixes). The paused answer keeps its earlier rounds (calls and results) and the continuation is given them again; they never run again.
    - An approved call still runs if the answer is continued long after the decision.
    - Outside production the fingerprint key is random per process, so a restart between pausing and continuing turns approved calls into `tool_failed`.
    - The buttons use `aria-disabled` and focus is not moved after a decision.
- **Known limitations:**
  - In the real check, Gemini answered the continued answer in French although the message was in English. The prompt still says to answer in the person's language. It was not investigated further, to stay within the 2 calls.
  - Approvals are decided only by the conversation's owner; editing a proposal before approving is not possible (deny and ask again).
- **Commit / push:** commits on `slice-5.4` plus this status update, merged into `main` and pushed; branch `slice-5.4` deleted.
- **Next smallest task:** Phase 5 exit gate, then Phase 6 (Slice 6.4, automated CI, as the owner asked)

### Slice 6.4 — Automated CI (GitHub Actions)
- **Date:** 2026-11-29
- **What changed:** `.github/workflows/ci.yml` runs on every push and pull request to `main`, with read-only permissions and no secrets.
  - **Backend job.** PostgreSQL 17 as a service container; `ruff check .` and `ruff format --check .`; every backend test through `scripts/run_tests.py`, so the batches and the six isolation parts run one process each, as locally. `REQUIRE_DATABASE_TESTS=1` (new, in `backend/tests/conftest.py`, with a test) fails the run if any test is skipped, so a missing database can never look like a pass.
  - **Frontend job.** `npm ci`, lint, typecheck, tests and build.
  - **No real provider.** The model provider is the mock (the tests force no provider at all), and real-provider checks are scripts that CI never runs.
- **Decisions (owner, 2026-11-29, autonomous-run brief):** push and pull request to `main`; a PostgreSQL service container; backend lint, format and chunked tests including the isolation parts; fail if database tests are skipped; frontend lint, typecheck, test and build; no secrets; mock provider only; up to 3 attempts at CI-environment fixes.
- **Assumptions (taken without the owner):** PostgreSQL 17 (15 or newer is required; the local server is 18.6), Python 3.14 and Node 24 as on the development machine; `ENVIRONMENT=development` as in a local run; a run on `main` is never cancelled by a newer push, only a pull request's is; any skipped test fails CI (no test skips on purpose today).
- **Plan:** `docs/plans/2026-11-29-2330-feat-automated-ci-plan.md`.
- **First runs:**

| Run | Result | Notes |
|---|---|---|
| 46297299105 | FAIL (backend), frontend PASS | Linux found two real problems, both fixed in `51e1dc1`. The worker swept orphaned knowledge files only after the monotonic clock passed ten minutes, which on a freshly started machine is not at start. The memory-limit test read a tiny file that fits in memory the process already has, so on Linux the 1 MB limit was never reached; it now reads 1.5 MB (below the text limit) and expects `text_too_long` on every system |
| 46299039780 | PASS (backend and frontend) | Backend: lint, format, 11 batches and the 6 isolation parts, nothing skipped. Frontend: 290 tests, lint, typecheck, build |

- **Review:** one independent reviewer, reading only: no P0 or P1. Applied: run as a local run does (`ENVIRONMENT=development`), and never cancel a run on `main`. Not changed (P3, recorded): ~~actions are pinned by tag, not commit SHA~~ (fixed 2026-11-30: pinned to full SHAs with the version in a comment); typecheck runs without the gitignored `next-env.d.ts` (fine today, would break on a CSS module or image import); the guard fails on any skipped test, not only database tests.
- **Known limitations:** `uvloop`, pulled in on Linux by `uvicorn[standard]`, is not pinned in `constraints.txt`, which was made on Windows. CI is a check only: there is still no deployment, backups or monitoring.
- **Commit / push:** on `main`, pushed; branch `slice-6.4` deleted.
- **Next smallest task:** the rest of Phase 6 (usage ledger, activity history, observability, security review), and the items under "Must fix before any deployment"

### Step 0 fixes — language, continued answers, pinned actions
- **Date:** 2026-11-30
- **What changed:**
  - The runtime rule says to answer in the language of the person's latest message, also when excerpts, notes, tool results or earlier answers are in another language (the French continuation in the Slice 5.4 real check). The four prompt snapshots changed with it.
  - An answer that pauses for approval keeps its earlier rounds of the same turn (the calls the model made and their escaped results) in the private `paused` JSON, and the continuation is given them again before the reply that waits. Only that reply's own text goes with its calls. Rows paused before this change still continue (they have no earlier rounds). Earlier calls never run again.
  - GitHub Actions are pinned to full commit SHAs, with the version in a comment: checkout v4.4.0, setup-python v5.6.0, setup-node v4.4.0.
- **Tests:** `test_runtime_approvals.py` (earlier rounds given again and not re-run; the language rule in the continued prompt), the prompt snapshots. The earlier-rounds test fails when the rounds are left out (checked by hand).
- **Assumption:** proven on the mock only; no real Gemini call was made for the language rule.
- **Review:** no separate reviewer for these three small fixes (the brief asked for one commit); they are covered by the next slice's reviewer, who reads `main`.

### Slice 6.1 — Usage ledger
- **Date:** 2026-11-30
- **What changed:**
  - New table `usage_records` (migration `0016`): one row per model call that was sent, with purpose (`builder`, `chat`, `tool_followup`, `approval_continue`), provider, model, status (`succeeded`, `failed`, `cancelled`, `timed_out`), tokens in and out, and a cost estimated from the price table (the mock costs 0). No content and no conversation id.
  - ADR-0005 decision 3: `workspace_id`, `user_id`, `agent_id`, `execution_id` and `spend_id` are `ON DELETE SET NULL`, and `workspace_ref`/`user_ref` are plain copies that are never cleared. The foreign keys are deferrable (checked at commit), because one delete can reach a row through two links.
  - Recorded by the builder and by every round of the runtime, including a call left when the reader goes away mid-stream (cancelled). Tokens the provider did not report stay NULL, and so does the cost. A call the spending limit refused was never sent and is not recorded. A link whose row was deleted during the call is left out; the workspace and person stay.
  - Reconciliation with `provider_spend`: `MeteredProvider` puts the spending row's id on the completion (`Completion.spend_id`), only once that row holds the real cost; the usage row links it (unique) with the same cost. The spending limit sums `provider_spend` only and the usage view sums `usage_records` only, so nothing is counted twice. The spending total can be higher: it keeps the worst-case reservation of a failed call that may have been charged, which the ledger shows as unknown.
  - `GET /api/workspaces/{id}/usage?month=YYYY-MM` (UTC month, current by default): owners get the workspace totals, by agent and by member; members get only their own, with no member list. Deleted agents and former members are grouped without names.
  - A Usage page in the sidebar, with a month picker.
  - The isolation matrix has a seventh part, `usage` (also `scripts/run_tests.py`), and its fixture has usage rows, so a leak would show an agent's name.
- **Decisions (owner, autonomous-run brief of 2026-11-30):** ADR-0005/0006 rules; every model call recorded with tokens, estimated cost, provider, model and status; owners see a monthly summary by agent and by member, members only their own; reconcile with the spending table without double counting.
- **Assumptions (taken without the owner):** UTC calendar months; owners see members' counts and costs (activity, never content); a row that cannot be written is logged by type and the answer goes on; a draft the model wrote that failed validation is a succeeded call; no new limit in this slice (the spending limit, the draft throttles and the tool caps stay as they are).
- **Tests:** `test_usage_ledger.py` (17), `test_usage_api.py` (13), the `usage` isolation part, `usage.test.tsx` (6), the shell link test.
- **Break one guard:** 14 of 14 caught (scratchpad `guards61.py`): member scope, workspace filter, member list for owners only, former member's email hidden, month end, unknown tokens, the spend link both ways, the link fallback, rounds recorded, purposes of later rounds and of continuations, builder recording, earlier rounds kept (Step 0).
- **Browser check:** `docs/manual-checks/usage-browser-check.js`, 21 of 21 passed after one fix: the tables scroll on narrow screens, so their wrapper is now a focusable, labelled region (axe `scrollable-region-focusable`). Dark mode included; the throwaway account was deleted.
- **Review:** one independent reviewer, reading only. No P0 or P1. Fixed: (P2) a call whose agent or execution was deleted during it lost its workspace link and fell out of the owner's totals; now only the missing links go, and the summary filters on `workspace_ref`. Fixed P3s: calls the spending limit refused are not recorded; `spend_id` only after the spending row was corrected; one query for the link check; stale month responses ignored; `max` on the month input; an always-mounted status region; corrected comments on the deferred keys. Not changed (P3, recorded): a completion already queued when a stop or the length limit ends the round is not read, so that row shows unknown tokens and no spend link (nothing is counted twice); a call refused as `uncharged` by the provider before any work is still recorded as failed (the flag does not survive `_known`).
- **Verification:** `/verify` was stopped by the development tooling for low memory. Its tests were run by hand instead: all 56 other backend files one per process, the seven isolation parts one per process, ruff lint and format, frontend lint, typecheck, 296 tests and the build: all passed.
- **Correction (2026-11-30, found by CI run 46332811916):** that by-hand run was wrong. Its check matched only a lowercase "failed" in the last output line, so two failing files looked green: `test_agent_builder.py` (a test of `_call`, whose return value Slice 6.1 changed) and `test_run_tests_script.py` (the two new frontend test files were not in `.gstack/pregate.json`). CI on `main` failed on them. Both were fixed on `slice-6.2`, and every by-hand run since judges each file by its exit code.
- **Plan:** `docs/plans/2026-11-30-0100-feat-usage-ledger-plan.md`.
- **Commit / push:** on `main`, pushed; branch `slice-6.1` deleted.
- **Next smallest task:** Slice 6.2, activity and execution history.

### Slice 6.2 — Activity and execution history
- **Date:** 2026-11-30
- **What changed:**
  - `GET /api/workspaces/{id}/activity?before=<run id>`: the caller's own runs in the workspace (executions of conversations they started), newest first, 25 a page, keyset paginated on (started time, id). Each run: agent (the name of the version that made it), version, status, the server's error code, start and end, duration, the tools that ran (succeeded calls only), model calls and their estimated cost (unknown when any call's cost is). No message text, tool arguments, results or conversation id (an existing guard forbids `conversation_id` in any schema); a run links to the person's conversations with that agent.
  - A cursor that is not one of the caller's own runs in this workspace is refused with 422 `unknown_cursor`, the same for someone else's, another workspace's or a deleted one, so it cannot probe for runs. The page then starts again from the newest runs.
  - `GET /api/workspaces/{id}/activity/summary?month=`: owners only (members 403): the month's runs by status, how many people ran agents and how many agents ran. Counts only.
  - Migration `0017`: indexes on `conversations(workspace_id)` and `executions(conversation_id, started_at)` for these queries.
  - An Activity page in the sidebar: own runs with "Show older runs", and the workspace counts for owners (a failure of the counts leaves the owner's own runs on the page).
  - Isolation: the `usage` part takes `/activity`. The fixture now remembers each conversation's run id, and the outsider, own-workspace and teammate tests fail if another person's run id shows; owner-only reads may refuse members with 403 (`OWNER_ONLY_READS`), and the body is still checked. Checked by hand: dropping the per-person filter now fails the matrix.
- **Decisions (owner, autonomous-run brief of 2026-11-30):** each person sees their own runs (agent, time, status, duration, tools used, cost) without message text; owners see workspace counts only, never others' private conversations; paginated; isolation-covered.
- **Assumptions (taken without the owner):** no new state: the transitions already exist and are enforced by the `executions` constraints (Slices 3.3 and 5.4); builder drafts are not runs (they show in Usage); error codes are the server's own and safe to show; owners see how many people ran agents (a count, not who); the shown name is that of the version that made the run.
- **Tests:** `test_activity_api.py` (16), the isolation matrix, `activity.test.tsx` (6), the shell link test.
- **Break one guard:** 8 of 8 caught (scratchpad `guards62.py`), after adding three tests that the first run showed were missing (a failed tool is not "used", a month leaves out later months, other workspaces are left out of the counts).
- **Browser check:** `docs/manual-checks/activity-browser-check.js`, 19 of 19 (27 runs over two pages, no message text in the page, owners' counts, four sizes and dark mode, no axe violations). One lesson: stopping the dev server's task left its Node child holding port 3000; servers are now stopped by port.
- **Review:** one independent reviewer, reading only. No P0 or P1. Fixed: (P2) the isolation matrix could not see a leaked run (now checks run ids); (P2) a stale cursor left "Show older runs" failing in a loop (now starts again); (P2) the summary had no fitting index (migration 0017); (P3) name of the run's own version; summary failure no longer hides the owner's runs; newly loaded runs are announced; state updates use the latest state; tests for equal start times and another workspace's cursor.
- **Verification:** `/verify` was not started again after the memory stop in 6.1. By hand, judged by exit code: all 57 other backend files one per process, the seven isolation parts one per process, ruff lint and format, frontend lint, typecheck, 302 tests and the build: all passed.
- **Plan:** `docs/plans/2026-11-30-0400-feat-activity-history-plan.md`.
- **Commit / push:** on `main`, pushed; branch `slice-6.2` deleted.
- **Next smallest task:** Slice 6.3, reliability and observability.

### Slice 6.3 — Reliability and observability
- **Date:** 2026-11-30
- **What changed:**
  - Logs: one JSON object per line (`LOG_FORMAT=json`, the default; `text` for local reading): time, level, logger, message and `request_id`. An exception is logged by its class name only, in both formats: no message, no traceback. uvicorn's own loggers (`uvicorn`, `uvicorn.error`, `uvicorn.access`) are taken over, so a crash's traceback can no longer reach the logs through them. The request id (`X-Request-ID`) is in a context variable that the answer, Gemini and tool threads copy. The existing log-privacy tests still pass.
  - Readiness: `/api/health/ready` also reports `worker: ok | stale | none | unknown`, from a `worker_heartbeats` table (migration `0018`): written when a worker starts and every 15 seconds between jobs, removed when it stops cleanly, compared on the database's clock. `ok` means a beat within 150 seconds (a job may hold its lease for two minutes). Readiness still depends on the database only.
  - Metrics: `GET /api/internal/metrics` with `Authorization: Bearer <METRICS_TOKEN>` (new setting). Request counts by method, route template and status class; server errors (also a crash mid-stream); model call latency by purpose (count, failures, total and max ms; a call the reader stopped is not a failure); jobs by status; the worker status. Without a token it answers the same 404 as an unknown path, before any database work, and it is not in the API schema. Methods outside a fixed set count as `OTHER`, and 405s as `unmatched`, so labels cannot grow without limit.
  - Worker: `serve()` stops between jobs on SIGINT or SIGTERM. The running job finishes; its extraction child now runs in its own process group, so the same Ctrl+C or service stop no longer kills it. Then the heartbeat row goes and it logs `worker stopped`. A failed heartbeat never stops the jobs.
  - `docs/RUNBOOK.md`: the three processes, health and metrics, logs, common failures, rotating the Gemini key, backups and restore. `backend/.env.example` documents `LOG_FORMAT` and `METRICS_TOKEN`. A stray control character in a README command was fixed.
- **Decisions (owner, autonomous-run brief of 2026-11-30):** structured JSON logs with the request id on every line and no private text; readiness reporting the worker heartbeat; basic metrics at an owner-only or internal endpoint; graceful worker shutdown; a runbook (start and stop, common failures, Gemini key rotation, restore from a backup).
- **Assumptions (taken without the owner):** "internal" rather than owner-only, because server metrics span every workspace; a shared bearer token until a deployment adds a private network; per-process metrics with no library; no hosted error monitoring (no account exists).
- **Tests:** `test_observability.py` (24), `test_health.py`, `test_processing.py` (the worker test now stubs the heartbeat, so it never writes to the development database), `test_migrations.py`.
- **Break one guard:** 12 of 12 caught (scratchpad `guards63.py`).
- **Live check:** the real uvicorn server and worker against the development database: every line JSON (uvicorn's included), readiness `worker: ok`, metrics 404 without a token. Both processes were stopped by port and command line.
- **Review:** one independent reviewer, reading only. Fixed: (P1) uvicorn's loggers kept their own handlers, so an unhandled exception's message and traceback still reached the logs; (P2) made-up HTTP methods could grow the metrics without limit; (P2) Ctrl+C or a service stop killed the running extraction, failing a good file; (P2) a busy worker showed as stale and the runbook said to kill it. Fixed P3s: the metrics route answers like an unknown path before any database work and is out of the schema; the unhandled-error line carries the request id; a crash mid-stream counts as an error; a stopped call is not a failure; database clock for heartbeats; a failed beat no longer skips jobs; runbook wording for several processes and for worker lines. Not changed (P3, recorded): another method on the metrics path still gets 405; on Windows a stop is seen within the 2-second idle wait.
- **Verification:** by hand, judged by exit code: all 58 other backend files one per process, the seven isolation parts one per process, ruff lint and format. No frontend change in this slice.
- **Plan:** `docs/plans/2026-11-30-0600-feat-observability-plan.md`.
- **Commit / push:** on `main`, pushed; branch `slice-6.3` deleted.
- **Next smallest task:** Slice 6.5, security and release review, then the MVP exit gate.

### Slice 6.5 — Security and release review
- **Date:** 2026-11-30
- **What changed:**
  - **The pre-launch audit**, adapted to this stack (`.audit/pre-launch-security-audit.pdf` was written for React/FastAPI/MongoDB/Expo apps on Emergent: MongoDB checks applied as PostgreSQL/SQLAlchemy, Emergent Auth, the Universal LLM Key and Expo skipped). 67 checks: 41 passed, 7 failed (4 fixed, 3 open), 1 can't verify (database network access, no deployment), 18 not applicable (payments, mobile, OAuth, webhooks, Supabase). Four more findings outside the checklist. Findings by severity: Critical 1 (fixed), High 2 (1 fixed, 1 open: needs the owner), Medium 4 (2 fixed, 2 open: need the owner), Low 4 (1 fixed, 3 open). Full findings, with masked evidence only, are in `AUDIT.md` (gitignored, never committed).
  - **Dependencies.** pip-audit over the backend environment: 0 vulnerabilities. npm audit: 2 critical (vitest's `tinypool`), 1 high and 1 moderate (PostCSS inside Next.js), 1 moderate (`@vitest/mocker`), all in the test or build toolchain. Fixed without `--force`: vitest `^4.1.12` (one major version, deliberately; 304 tests pass unchanged) and an npm override `postcss ^8.5.33` (a minor update that avoids Next 16). npm audit now reports 0.
  - **Account deletion** (High, audit 12.3, the known gap since Slice 1.3). `POST /api/auth/delete-account` with the password and the typed confirmation "delete my account", and a section on the Account page. A wrong password counts as a failed sign-in, and a refusal after the right password does not. It refuses while the person is the last owner of a workspace with other members, and deletes the workspaces they alone belong to, with their files (removed after the commit). Their memberships, conversations and notes go everywhere (ADR-0005 decision 5); agents they made in shared workspaces stay; usage rows stay without the account (decision 3). PRD AUTH-5.
  - **Owners' actions are logged** (Medium, audit 10.5): role changes, removals, leaving, agent and workspace deletion, account deletion. Ids and roles only.
  - **Security headers** (Medium, audit 10.1): `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, on pages (`frontend/next.config.ts`) and on every API response, crash responses included (`backend/app/core/security_headers.py`). The browser check showed that Next does not add its headers to proxied `/api` responses. No CSP yet (report-only first, open as Low).
  - **Deadlocks and serialization failures** in a limited write are reported as busy (503, retry), like a lock timeout, instead of a 500.
  - `SECURITY.md` (how to report a vulnerability privately, scope); `README.md` points to it and to the runbook; `docs/MASTER_PRD.md` AUTH-5.
- **Open, recorded:** privacy policy and terms (High, BLOCKED on the owner: legal text); CAPTCHA on signup (Medium, needs a Turnstile account and keys); email verification and password reset (Medium, needs an email provider); CSP (Low); Linux-only packages unpinned and not audited (Low); knowledge polling while the tab is hidden (Low). All in the deployment checklist of the MVP exit gate.
- **Decisions (owner, autonomous-run brief of 2026-11-30):** run the audit adapted to PostgreSQL/Next.js/Gemini with findings in `AUDIT.md` (gitignored, masked secrets only); run pip-audit and npm audit without forced upgrades; fix every Critical and High, Medium where small, record the rest; then write the MVP exit gate.
- **Assumptions (taken without the owner):** the vitest major upgrade is not a "forced upgrade" (it was chosen and tested, not `npm audit fix --force`); account deletion counted as High and was built, rather than recorded; a made-up key-shaped string in an old test commit is not a leaked secret (its body is a test value, and it was split in two in 70079c8); headers were added despite the checklist's "report only", because the owner asked for small Medium fixes and the four headers cannot break the app.
- **Tests:** `test_account_deletion.py` (12), `test_admin_events.py` (2), `test_write_timeouts.py` (deadlock and serialization failure), `test_health.py` (headers on API and crash responses), `AccountView.test.tsx` (2 new).
- **Break one guard:** 9 of 9 caught (scratchpad `guards65.py`), after fixing a test that did not check a workspace the person alone belonged to, and a guard aimed at the wrong line. The throttle fix was checked by hand: without it, the new test fails.
- **Browser checks:** `docs/manual-checks/account-browser-check.js` 25 of 25 (headers on a page and on `/api`, wrong password refused with the session kept, deletion signs out and the account cannot sign in, four sizes and dark mode); re-run `auth-browser-check.js` 22 of 22 and `chat-browser-check.js` 48 of 48 (with `MOCK_PROVIDER_SCENARIO=slow`). Servers stopped by port.
- **Review:** one independent reviewer, reading only. No P0 or P1. Fixed: (P2) a refused deletion with the right password still counted as a failed sign-in, so a few refusals locked the account out of signing in; (P2) deletion can deadlock with a concurrent promotion or a write on another device, which gave a 500 (now busy, and the docstring says so); (P3) crash responses lacked the headers; contradictory header comments; tests for files, a co-owned workspace and refusals. Not changed (P3, recorded): a request already waiting on another device when the account is deleted can end in a 500 (clean rollback; the next request is 401).
- **Verification:** by hand, judged by exit code: all 60 other backend files one per process, the seven isolation parts one per process, ruff lint and format; frontend lint, typecheck, 304 tests, build, npm audit 0.
- **Plan:** the brief's Step 4 and `AGENT_BUILD_GUIDE.md` Slice 6.5 (no separate plan file: the audit document is the checklist).
- **Commit / push:** on `main`, pushed; branch `slice-6.5` deleted.
- **Next smallest task:** the owner's items in the deployment checklist (MVP exit gate), starting with a host, the privacy policy and terms.

### Beta B.1 — Signup cap (MAX_ACCOUNTS)
- **Date:** 2026-11-30
- **What changed:** `MAX_ACCOUNTS` (default 25; 0 closes signup) caps how many accounts exist at once, for the open public beta (about 20 people). Beyond it, signup answers 403 `signup_full` with "The beta is full right now…", shown on the signup page. The count is taken under a transaction-level advisory lock (`SIGNUP_LOCK_KEY`) that every registration holds until it commits, so parallel signups cannot pass it; a cheap count before hashing spares a full beta the hashing cost, and the count under the lock decides. A full beta answers the same for a taken and a new email. Deleted accounts free their place. Runbook: "Raising the beta's size".
- **Decisions (owner, beta brief of 2026-11-30):** the cap, its default, a friendly message, counted under a lock.
- **Assumptions:** 403 (not 409 or 503) for a full beta; a refused signup still counts against the per-IP signup throttle (5 an hour), which limits hammering; seed or check accounts count toward the cap.
- **Tests:** `test_signup_cap.py` (5: refusal and message, no email enumeration, 0 closes, deletion frees a place, a real two-connection race with one place left: exactly one 201), `AuthForm.test.tsx` (the message is shown).
- **Break one guard:** 2 of 2 caught (lock removed; `>` instead of `>=`).
- **Browser check:** none for this change alone (the message uses the existing form alert, covered by the unit test); the signup page is checked in the browser in B.2 and B.3.
- **Review:** one independent reviewer, reading only: no P0 to P2. Fixed (P3): hashing before learning the beta is full; `MAX_ACCOUNTS` added to `backend/.env.example`. Recorded (P3): refused attempts use the signup throttle; an environment that already has 25+ accounts closes signup when this deploys.
- **Verification:** by hand, by exit code: `test_signup_cap.py`, `test_auth_api.py`, `test_auth_throttling.py`, `test_account_deletion.py`, `test_workspace_concurrency.py`, ruff; frontend `AuthForm.test.tsx`.
- **Commit / push:** branch `beta-signup-cap`, merged to `main`.

### Beta B.2 — Cloudflare Turnstile on signup and on login after failures
- **Date:** 2026-11-30
- **What changed:**
  - **Server-side verification** (`backend/app/modules/identity/captcha.py`): the widget's token is checked with Cloudflare's siteverify (secret, token, client IP; 5 s timeout), and must come back `success: true` for the right action (`signup` or `login`) on a host in `ALLOWED_ORIGINS`. Fails closed: Cloudflare unreachable, an error status, bad JSON or our secret refused = 503 `captcha_unavailable`; anything else = 400 `captcha_failed`; no token = 400 `captcha_required`. Tokens and secrets are never logged; `signup_captcha_refused` / `login_captcha_refused` events carry ids and IPs only. No database transaction is open during the call.
  - **Signup always needs it**, after the throttle and the cap's cheap count (a full beta never calls Cloudflare).
  - **Login needs it after `LOGIN_CAPTCHA_AFTER_FAILURES` (3)** failures for the account or from the network, counted from the existing login throttle rows. The attempt is recorded first and then counted, so parallel attempts see each other. A refused check takes its attempt back, so it never uses up the person's limit.
  - **Checks sent to Cloudflare are limited** per network (`CAPTCHA_CHECK_LIMIT_PER_IP`, 30 per 15 minutes; 429 after).
  - **Keys from the environment:** `TURNSTILE_SECRET_KEY` (API) and `NEXT_PUBLIC_TURNSTILE_SITE_KEY` (frontend build). Production refuses to start without the secret while signup is open (`MAX_ACCOUNTS > 0`), and refuses Cloudflare's test secrets. Development and tests use Cloudflare's official test keys; the test secrets are answered locally as Cloudflare documents them, without the network. In production with signup closed and no secret, login skips the check rather than lock people out.
  - **Frontend:** `Turnstile.tsx` (explicit render, a fresh widget after every attempt since a token is single-use, "Try it again" when the widget errors, a message if it cannot load or if a production build has no site key); `AuthForm.tsx` shows it on signup, and on login once the server answers `captcha_required` or `captcha_failed`. The submit button waits for the check; the waiting text is in a polite live region.
  - **Browser checks:** every check loads `/register` with `waitUntil: "load"`, because Cloudflare's widget keeps one request open forever (never network-idle); the button stays disabled until hydration and the check. The forged `X-Forwarded-For` step of `auth-browser-check.js` now expects `401,401,401,400,400,400` (the network's failures ask for the check; a believed forged address would not). The five backend `*_check.py` scripts send Cloudflare's test token.
- **Decisions (owner, beta brief of 2026-11-30):** Turnstile on signup and on login after repeated failures, server-side verification, keys from the environment, production refuses to start without the secret when signup is open, test keys in development and tests, mocked verification in tests.
- **Assumptions:** 3 failures, per account or per network (an attacker can make a victim click the check once, never lock them out); 400 for captcha errors; fail closed when Cloudflare is down (signup and post-failure logins stop until it is back); the client IP is sent to Cloudflare (named in the privacy policy, B.3).
- **Tests:** `test_captcha.py` (required, failed and unavailable with a fake `httpx.post`; what is sent; action and hostname; test secrets; no token in logs; a full beta skips Cloudflare; login after failures per account and per network; refusals use no attempts; the per-network check limit; closed signup without a secret). `test_auth_settings.py`: production with open signup needs the secret, closed signup does not, test secrets refused. `AuthForm.test.tsx` and `Turnstile.test.tsx`: widget lifecycle, a fresh token per attempt, retry, login asks only when told, missing site key.
- **Break one guard:** 14 of 14 caught (scratchpad `guards_ts2.py`), after strengthening the "success must be true" test, which the action check had been passing for it.
- **Browser checks:** `docs/manual-checks/turnstile-browser-check.js` 13 of 13 with the real Cloudflare widget and test keys (signup shows the widget and opens once it passes; 375px; login asks after 3 wrong passwords and signs in with the check; dark mode; signup without a token refused). `auth-browser-check.js` 22 of 22, `account-browser-check.js` 25 of 25. Login failures from one machine last 15 minutes, so the Turnstile check runs last; development throttle rows were cleared between runs. **Pre-existing, development only:** `dashboard-browser-check.js` fails at "the first Tab stop is the skip link", because the Next.js dev tools button (`nextjs-portal`) takes the first Tab stop on the dev server. Reproduced without the signup page, so not caused by this change; not fixed (a production build has no dev tools).
- **Review:** one independent reviewer, reading only. Fixed: (P1) production with signup closed and no secret would have answered 503 to every login after 3 failures, so anyone could lock an account out; (P1/P2) the failure count was read before recording the attempt, so a burst of parallel attempts skipped the check; (P2) refused checks were unlimited calls to Cloudflare; (P3) action and hostname were not checked; (P3) a widget error left a disabled button with no message. Recorded (P3): three failures against an email or from a shared network put the check on everyone there (runbook).
- **Verification:** by hand, by exit code: `test_captcha.py`, `test_auth_settings.py`, `test_auth_api.py`, `test_auth_throttling.py`, `test_account_deletion.py`, `test_signup_cap.py`, `test_route_inventory.py`, `test_origin_guard.py`, `test_health.py`, `test_observability.py`, `test_workspace_concurrency.py`, ruff. Frontend: auth tests (27), lint, typecheck.
- **Commit / push:** branch `beta-turnstile`, merged to `main`.

### Beta B.3 — Privacy Policy and Terms of Use (DRAFTS: NEEDS OWNER REVIEW)
- **Date:** 2026-11-30
- **Status of the documents: DRAFTS, NEEDS OWNER REVIEW before the beta opens.** Drafted from what the app does, not by a lawyer. Placeholders to fill in `frontend/src/config/legal.ts`: operator name, contact email, country (also the governing law), database region, backup days, log days. When either document changes, change `version` there and `TERMS_VERSION` in `backend/app/modules/identity/service.py` together (a test checks they match).
- **What changed:**
  - `/privacy` and `/terms`, plain language. Privacy covers: what is collected (account, content, tool-call fingerprints, usage records, IPs in logs and throttle records, one cookie, the last workspace id in the browser); why; Google Gemini on the paid tier as processor (what it receives, chat and the builder, and Google's paid-tier terms), Cloudflare Turnstile, Vercel, Railway, Neon; who in a workspace sees what (members see agents, documents, members' emails and roles; owners see usage per member with emails; never conversation text); retention (account and content until deleted, sessions, throttle records, logs, backups, usage rows kept under a random account id); deletion (including the only-owner refusal, and that agents and documents added to shared workspaces stay); 18+ only and not for the EEA, UK or Switzerland. Terms cover: eligibility, an "as is" beta that may change or end, content ownership and the licence to process it, AI answers can be wrong, acceptable use, ending use, liability, changes, contact and governing law.
  - **Signup checkbox, required:** "I am 18 or older, I am not in the EEA, the UK or Switzerland, and I accept the Terms of Use and the Privacy Policy" (links open in a new tab). Enforced on the server: `accept_terms` must be JSON `true` (`StrictBool`, checked even when missing), else 422 on the field. Acceptance time and version are stored on `users` (migration `0019`, additive and nullable; earlier accounts have NULL). The box is `aria-required`, gets focus and an error when left unticked, and the error clears once it is ticked.
  - **Footer on every page** (root layout): "Agently beta · Privacy Policy · Terms of Use".
  - **Deploy guard:** `next.config.ts` throws during a Vercel production build (`VERCEL_ENV=production`) while any placeholder in `legal.ts` is unfilled, naming them. Previews and local builds go on.
  - Browser checks and the five backend `*_check.py` scripts tick the box / send `accept_terms`.
- **Decisions (owner, beta brief of 2026-11-30):** draft both pages from what the app actually does; link them on signup with a required checkbox and in the footer; mark them as needing owner review here.
- **Assumptions:** one checkbox for age, region and both documents; the server enforces and records it (the brief asked for the checkbox; recording it gives proof of acceptance); no re-acceptance flow when the version changes (the Changes sections promise notice instead); the placeholders live in the repository (the operator's name and contact address are public on the pages anyway); a production build fails rather than shipping placeholders.
- **Tests:** `test_terms_acceptance.py` (missing, false, "yes" and 1 refused with nothing created; time and version recorded; not in the public user; the backend version matches `legal.ts`), `test_migrations.py` (0019 matches the models), `AuthForm.test.tsx` (box required, focus, aria, error clears, server refusal shown on the box, login has none), `legal.test.tsx` (footer links, key statements on both pages, the placeholder finder).
- **Break one guard:** 5 of 5 caught (scratchpad `guards_legal.py`). The deploy guard was checked by hand: `VERCEL_ENV=production npx next build` fails naming the six placeholders; a plain `npm run build` passes.
- **Browser checks:** `docs/manual-checks/legal-browser-check.js` 20 of 20 (both pages: heading, title, required statements, 375px light and 1280px dark without sideways scrolling; footer links from home; the signup page and signed-in pages have the footer; the box is unticked, its Terms link opens a new tab and keeps the form; unticked is refused with a message; ticked signs up; the API refuses a signup without acceptance). `auth-browser-check.js` 22 of 22: its sign-in step now passes the human check when a re-run inherits this machine's failures, and its forged-address step accepts a re-run that starts at 400. Screenshots of `/register` and `/privacy` looked right.
- **Review:** one independent reviewer, reading only, checking every claim against the code. Fixed: (P0) placeholders could ship (now the deploy guard, plus the launch blocker above); (P1) "usage records keep no link to you" was false (they keep `user_ref`; logs and backups can tie it back for a while); (P1) members also see each other's emails and roles, and the workspace's agents and documents, and owners see usage with emails; (P2) the agent builder sends the description to Gemini; documents in shared workspaces also stay after deletion; deletion is refused for the only owner of a shared workspace, and members cannot delete agents; when the Turnstile widget loads; (P3) session rows stay until account deletion; throttle records also cover messages, uploads and edits; tool-call fingerprints and pending approvals; no promise of email notice (there is no email yet); a real link to the security policy; checkbox `aria-required`, focus and clearing; a test that could not fail. Recorded: no re-acceptance flow; seed accounts have no acceptance.
- **Verification:** by hand, by exit code: `test_terms_acceptance.py`, `test_migrations.py`, `test_captcha.py`, `test_auth_api.py`, `test_signup_cap.py`, `test_schema_constraints.py`, `test_auth_settings.py`, `test_account_deletion.py`, `test_auth_throttling.py`, `test_run_tests_script.py`, `test_delete_check_accounts.py`, ruff. Frontend: auth and legal tests (34), lint, typecheck, build. One run of the auth tests failed once and did not repeat in three more runs (not explained; recorded).
- **Commit / push:** branch `beta-legal`, merged to `main`.

### Beta B.4 — Uploaded files in the database, for a worker on another machine
- **Date:** 2026-11-30
- **Why:** the beta runs the API and the worker as two Railway services (owner's brief), and Railway services cannot share a disk (Railway staff: one volume per service; their suggested workaround is a shared store such as PostgreSQL). Uploaded files were kept on the API's disk and read by the worker, so document processing would have failed on Railway.
- **What changed:** `KNOWLEDGE_FILE_STORE=disk|database` (default `disk`). With `database`, an upload's bytes are written to `knowledge_files` in the same transaction as its source record (migration `0020`, additive; foreign key to the source's storage name, `ON DELETE CASCADE`, so deleting a source, agent, workspace or account removes the files in the same transaction). The worker copies the bytes to a private file (0600, in the incoming folder) for extraction and removes it afterwards; the read transaction is ended with a commit before extraction, so no connection is held. A file kept by the other store (from before a switch) is still found. Runbook: "Where uploaded files live"; backups then include the files.
- **Decisions:** the owner's brief asked for a separate worker service; this is what makes that work with uploads.
- **Assumptions (taken without the owner):** PostgreSQL rather than object storage (no new account or key, files are in the database backups, at most 200 MB per workspace and about 20 users); reading a whole file (at most 10 MB) into memory on upload and per job is acceptable at this scale.
- **Tests:** `test_knowledge_file_store.py` (12): upload kept in the database and not on disk; the worker processes it and removes its copy; a missing file fails without retry; deletion of a source, agent, workspace or account removes the files; a refused upload leaves nothing; the disk store is unchanged; reading keeps the worker's claimed lease (not expired); files from before a switch in either direction are read. `test_migrations.py` lists the table.
- **Break one guard:** 6 of 6 caught (scratchpad `guards_fs.py` and by hand): the store setting ignored, the copy not removed, a rollback instead of the commit (caught after adding the lease test; it missed at first), the cascade removed from the model (caught by `test_migrations.py`) or from the migration, the worker reading the disk path.
- **Review:** one independent reviewer, reading only. Fixed: (P1) the rollback that ended the read transaction expired the job, so `lock_if_mine` compared the database's lease with itself and a worker whose lease had run out could overwrite the worker that took over (now a commit, with a test); (P2) switching the store stranded queued jobs (now the other store is tried); tests for workspace and account deletion. Recorded (P3): files a crashed upload leaves in the API's incoming folder are not swept by the API (the worker sweeps its own disk; Railway disks are wiped on redeploy); whole-file reads in memory (2-3 copies of up to 10 MB per concurrent upload); database growth (runbook); the foreign key points at a unique index, so that index cannot be dropped without CASCADE.
- **Browser check:** none (no change a browser sees).
- **Verification:** by hand, by exit code: `test_knowledge_file_store.py`, `test_knowledge.py`, `test_processing.py`, `test_knowledge_search.py`, `test_migrations.py`, `test_account_deletion.py`, `test_run_tests_script.py`, ruff.
- **Commit / push:** branch `beta-file-store`, merged to `main`.

### Beta B.5 — Deployment config (Railway, Vercel, Neon), DEPLOY.md, manual password reset
- **Date:** 2026-11-30
- **What changed:**
  - **Railway:** `backend/Dockerfile` (python:3.14-slim like CI, dependencies with `constraints.txt`, a non-root user) and `backend/start.sh`, one image for two services: `PROCESS=web` runs `alembic upgrade head` then `uvicorn --no-proxy-headers` on `$PORT`; `PROCESS=worker` waits for a current schema (`scripts/wait_for_schema.py`, up to `SCHEMA_WAIT_SECONDS`, 600) then runs `python -m app.worker`. Only the API migrates; `migrations/env.py` takes a session-level advisory lock, so two copies take turns. Railway's Config as Code (`railway.toml`) is deprecated and closed to new services, and its replacement (`.railway/railway.ts`) documents no Dockerfile or restart-policy option, so the services are configured in the dashboard, step by step in `docs/DEPLOY.md`.
  - **Client addresses (research recorded in `docs/DEPLOY.md` 2.3):** Railway's edge sets `X-Forwarded-For`, but Railway publishes no proxy ranges, its staff disagree on whether the header is replaced or appended to, the hop count is not fixed, and staff advise against picking an entry by position; and Railway's client is Vercel anyway. So `TRUSTED_PROXY_HOPS=0`, and `frontend/src/middleware.ts` (on Vercel only, `VERCEL=1`) passes the visitor's address from Vercel's `x-forwarded-for` (which Vercel overwrites) in `X-Agently-Client-IP` with `PROXY_SHARED_SECRET`. `backend/app/core/client_ip.py` believes it only with the right secret (constant-time), exactly one of each header and a valid address; visitors' copies are stripped by the middleware. A wrong secret logs a warning at most once a minute; production without a proxy secret or hop count logs a startup warning; a secret shorter than 32 characters stops production. Verified end to end with `next dev` (`VERCEL=1`): forged copies replaced, the visitor's address logged, a direct call with a wrong secret counted under the socket address.
  - **Vercel:** root `frontend`, `BACKEND_URL`, `NEXT_PUBLIC_TURNSTILE_SITE_KEY`, `PROXY_SHARED_SECRET` (Production only, never Preview; Fork Protection on).
  - **Neon:** direct (unpooled) connection string with `postgresql+psycopg://`; pgvector enabled (`CREATE EXTENSION vector`) but unused, full-text retrieval kept until the embedding retriever exists.
  - **`docs/DEPLOY.md`:** Neon, Railway, Vercel step by step; every environment variable per service (required or optional, how to generate); rotation of the proxy secret; a 12-step first-deploy smoke test, with step 5 (your own address in the logs) as the gate before inviting anyone.
  - **Runbook:** "Resetting a password by hand" (the request must come from the account's address, a code sent to that address proves the mailbox, `scripts/reset_password.py` sets a random 24-character password once, revokes every session and forgets the account's failures) and "Raising the beta's size" (B.1). README points to DEPLOY.md.
- **Decisions (owner, beta brief of 2026-11-30):** Vercel, Railway (API and a separate worker, uvicorn with `--no-proxy-headers`, only one runs migrations), Neon with pgvector enabled and full-text retrieval kept; DEPLOY.md with every variable and a smoke test; the runbook's manual reset and `MAX_ACCOUNTS`.
- **Assumptions (taken without the owner):** a Dockerfile rather than Railway's automatic builder (reproducible, Python pinned like CI); migrations at the API's start rather than Railway's pre-deploy command (works without dashboard settings Railway may rename; a failed migration fails the deploy's healthcheck); a signed header from Vercel instead of hop counting; the Neon direct connection for both services; uvicorn on `0.0.0.0`; `RAILWAY_DEPLOYMENT_DRAINING_SECONDS` suggested (25 for the API, 70 for the worker); the reset prints the password to the operator's terminal and nothing else.
- **Not verified here (BLOCKED on tools, recorded):** the Docker image was not built (no Docker on this machine), and nothing ran on Railway, Vercel or Neon: the first deploy is the test, with the smoke test in DEPLOY.md. The middleware headers reaching an external rewrite were verified with `next dev`, not on Vercel itself (smoke-test step 5 checks it).
- **Tests:** `test_deploy.py` (who may name the visitor's address, 10 cases; the throttles and logs use it end to end, and ignore it with a wrong secret; short secret refused; startup warning and its absence; the warning on a wrong secret at most once a minute, without the secret; two migrations take turns on the lock; `alembic upgrade head` from the command line commits and releases the lock; the worker's wait succeeds and gives up), `test_reset_password.py` (6: the new password works, the old one and every session do not; the account's failures are forgotten; unknown email; password alphabet; nothing without `--confirm`; printed once, never logged), `middleware.test.ts` (5).
- **Break one guard:** 9 of 9 caught (scratchpad `guards_dep.py`, `guards_dep2.py`, and the middleware's stripping by hand).
- **Review:** one independent reviewer, reading only. No P0 or P1. Fixed: (P2) the secret was offered to Preview deployments of a public repository (now Production only, with Fork Protection); (P2) a missing or mismatched secret would silently put every visitor in one bucket (now a warning, and smoke-test step 5 is a gate); (P3) the reset could not clear failures keyed on the person's network (now said in the runbook and the script's output); (P3) the command-line migration path was untested, a comment was wrong, and a failed unlock could hide the migration's error; (P3) DEPLOY.md gaps: connect timeout for the worker, secret rotation order, Cloudflare proxy in front of Vercel, draining time. Not changed: the worker's wait builds one engine (`get_engine` is cached), contrary to the review's P3. Recorded (Low): `constraints.txt` was generated on Windows, so Linux-only packages (`uvloop`, `httptools`) are not pinned in the image (audit X2).
- **Also fixed on the way (CI):** `test_providers.py` production tests lacked the Turnstile secret (B.2 broke them; caught by CI, not by my by-hand runs, which had not included that file); `test_processing.py` ran the extraction child's entry point inside the test process, which on Linux limited the whole test run's memory, so later tests failed to hash passwords once the batch grew. Since then the whole backend suite was run file by file (64 files) and the seven isolation parts, all passing.
- **Verification:** by hand, by exit code: every backend test file one per process and the seven isolation parts (before this slice's backend edits), then `test_deploy.py`, `test_reset_password.py`, `test_migrations.py`, `test_client_ip.py`, `test_auth_throttling.py`, `test_auth_settings.py`, `test_captcha.py`, `test_run_tests_script.py`, ruff; real `alembic downgrade 0019` / `upgrade head` and `scripts.wait_for_schema` on the development database. Frontend: all tests (325), lint, typecheck, build.
- **Commit / push:** branch `beta-deploy`, merged to `main`.

### Beta — CI fixes after the beta pushes
- **Date:** 2026-11-30
- **What happened:** CI on `main` failed after several beta pushes, each time on something the by-hand runs had not covered: (1) the new test files were not listed in `.gstack/pregate.json` (fixed in `6c7987a`, and again in each later slice); (2) `test_providers.py` production tests needed the Turnstile secret (`1035de9`); (3) `test_processing.py` ran the extraction child's entry point inside the test process, which on Linux limited the memory of the whole test run (`17a275c`); (4) frontend tests asserted focus, or clicked, before an effect had run, which fails on slower CI machines: two AuthForm tests of B.2 (`5d80b29`) and two older agent tests (`9df932c`, now `await waitFor(...)`; the assertions are unchanged). The rerun of the failed job (attempt 1) also failed. With these, CI run 46402715283 is green (backend and frontend).
- **Lessons (also in memory):** every new test file goes into the mapping in the same commit; a change to production startup checks needs the whole backend suite, file by file, before pushing.

### Design polish before the beta
- **Date:** 2026-11-30 to 2026-12-01
- **What changed:**
  - **Design direction and tokens** (`docs/design/DESIGN.md`): warm greys, one deep-green accent, Geist (self-hosted by `next/font`), type scale 13/14/16/20/28, 4/8 px spacing, 1 px lines instead of shadows, 8/10 px radius. All colours, type sizes and radii are CSS variables in `frontend/src/app/globals.css`, light and dark from the same names, exposed to Tailwind (`bg-surface`, `text-muted`, `border-line`, ...). Form-control edges have their own token at 3:1 against the page (WCAG 1.4.11).
  - **Shared pieces:** `buttonClass` / `primaryButtonClass` / `dangerButtonClass` / `linkButtonClass`, `components/surfaces.ts` (panels, divided lists, rows of figures), `Loading` skeletons (same words for screen readers), `AuthFrame`. Global base styles for form controls, link underlines, tables (tabular numbers), alerts and one accent focus ring.
  - **Every page restyled** without behaviour changes: shell and navigation, sign-in and signup, home (new plain tagline), dashboard, My Agents (one divided list, tabs), agent page and forms, chat (680 px column, the person's messages in a quiet block, the agent's as plain text under its name, sources small and muted, composer as one panel, delete set apart), knowledge, memory, usage and activity (rows of figures, tables in panels), settings, account, legal pages. Empty states say what to do next. The one main action of each view is the primary button; deleting uses the danger style.
  - **Dashboard reworked** into a calm overview: workspace name and New agent; agents, members (with your role), model calls and estimated cost this month (yours only for members); your five most recent answers linking to that agent's conversations. Each part loads on its own and shows a dash ("Not available" for screen readers) if it fails.
  - **Mock-only guard for checks** (owner's rule, above): `/api/health` names the model provider outside production; `docs/manual-checks/require-mock.js` stops every browser check and the screenshot script unless it is `mock`. Production's answer is unchanged (`{"status": "ok"}`).
  - Browser checks: every signup now waits for a live form (hydrated, human check passed) before typing, which removes an intermittent loss of typed input on the dev server; the activity and usage checks send the current notice (`disclosure`) with their messages, as the chat page does.
  - The owner's `frontend/src/config/legal.ts` (operator, contact, country, database region) is committed with this slice, at the owner's request. `backupDays` and `logDays` are still placeholders: a Vercel production build refuses to finish until they are filled.
- **Decisions (owner, design brief of 2026-11-30 and follow-up of 2026-12-01):** the direction above; mock only; no new UI library; no behaviour changes; the mock guard; screenshots before and after (gitignored, `docs/design/before/` and `after/`, 68 each: 17 pages, 1440 and 390 px, light and dark).
- **Assumptions:** deep green over ink blue; Geist over Inter; "Your recent answers" from the activity list stands in for "recent conversations" (the activity rows have the agent but deliberately no conversation id); figures two per row on phones.
- **Accident recorded:** 48 real Gemini calls during the first screenshot and check runs; see "Rule: browser checks and screenshots run on the mock only" at the top. The "before" screenshots were partly taken against real Gemini.
- **Builder check's 4 failures on main:** caused by the real provider (it expects the mock's labelled sample draft); on the mock it passes 54 of 54. Not test-side, nothing to fix.
- **Tests:** frontend 327 (dashboard tests rewritten for the new overview: figures, recent answers, empty and failed parts; four focus assertions now wait for the effect that moves focus); backend `test_health.py` (provider named outside production, nothing more in production).
- **Browser checks, on the mock, one at a time:** account 25, activity 19, agents 116, approvals 21, auth 22, builder 54, chat 48 (slow mock), dashboard 99, legal 20, memory 42, tools 24, turnstile 13, usage 20, versions 59, workspace 15; all passing, axe included. Dashboard, agents and account re-run after the review fixes.
- **Review:** one independent frontend and accessibility reviewer, reading only. No P0. Fixed: (P2) the cost figure said "this month" for members, whose figure is their own; the failure dash and the loading figure had no text for screen readers; four figures in two columns overflowed at 320 px (smaller values on phones, wrap anywhere); (P3) invalid fields had no red edge; link underlines too faint inside muted text; the global alert colour overrode a component's own colour. Kept at the owner's request (P1 in the review): committing `legal.ts` with this slice. Recorded (P3): "Your role" sits inside the Members figure; skeleton live regions are mounted with their text; buttons' `self-start` in centred rows; usage and activity fetched even when the workspace is missing; the guard checks the provider once per run.
- **Verification:** frontend lint, typecheck, 327 tests (twice), production build; backend `test_health.py`, `test_route_inventory.py`, `test_run_tests_script.py`, ruff.
- **Commit / push:** branch `design-polish`, merged to `main`.

### Design polish, round 2
- **Date:** 2026-12-01
- **What changed (owner's list):** (1) the sidebar is fixed to the window's full height on large screens and scrolls on its own; (2) chat: the composer is pinned to the bottom while messages scroll, a day heading only where the day changes, time on hover, version only in the tooltip, "Remember this" only on hover or keyboard focus of the person's message (always shown on touch screens); (3) deleting a conversation or an agent moved into a closed "Danger zone" at the bottom, with its warnings and the typed-name confirmation unchanged; (4) agent pages have tabs (Overview, Chats, Knowledge, Memory, Versions) instead of inline links, and primary buttons use the same deep green in light and dark (`--primary`); (5) home: no system status for visitors (now `/dev/status`, not in production), and a static example answer with its source line under the buttons, drawn on the server with the chat's own `MessageItem` (moved to `features/chat/MessageItem.tsx`, no client code); (6) long emails in the sidebar are cut with an ellipsis, full text in a tooltip. `docs/design/DESIGN.md` has a "Round 2" section.
- **Assumptions:** a fixed sidebar with the page scrolling beside it (rather than an inner scrolling pane), so pages keep normal scrolling and links to anchors; the danger zone as native `<details>` (keyboard operable, closed by default); tabs as a navigation of links with `aria-current="page"` (each tab is its own page), not ARIA tabs; the version page keeps its own "Version history" link.
- **Tests:** frontend 331 (new `MessageItem.test.tsx`: the day shown only when asked, time and version only in the tooltip and for screen readers, "Remember this" a real button, the day change, the static preview with nothing to click); the versions and memory tests follow the new tab names, and the version list is now labelled "Versions".
- **Browser checks, on the mock, one at a time (all passing, axe included):** account 25, activity 19, agents 116, approvals 21, auth 22, builder 54, chat 48 (slow mock), dashboard 99, legal 20, memory 42, tools 24, turnstile 13, usage 20, versions 59, workspace 15; dashboard, agents, versions, memory and chat re-run after the review fixes. Checks updated: they open the Danger zone before deleting (the chat check also reads the agent's deletion warning there), and follow the Memory and Versions tabs. Screenshots: the script now grows the window to the page's height before shooting, so what is sized to the window (sidebar, pinned composer) is drawn as a person sees it.
- **Review:** one independent frontend and accessibility reviewer, reading only. No P0. Fixed: (P1) the focused skip link was hidden behind the fixed sidebar; (P2) the chat status line was removed from the accessibility tree while empty, so its next words could go unannounced; (P2) the pinned composer could cover focused content (now `scroll-padding-bottom`) and was tall on phones (the help line is for screen readers only there); (P2) the home page pulled the whole chat client bundle in (MessageItem now has its own file without client code); (P3) the tabs reuse the shared focus helper. Recorded, not changed: (P2) a sighted keyboard user on a device that can hover does not see the time of an agent's answer (no focusable element in it; the owner asked for time on hover; screen readers and the day headings still give it); (P3) "Danger zone" hides the delete headings from heading navigation until opened; the dark primary button is 2.3:1 against the page (its label carries it; text on it 8:1); two footers in browsers without `:has` (Firefox before 121); the email tooltip needs a mouse (screen readers read it whole).
- **Verification:** frontend lint, typecheck, 331 tests, production build; backend `test_run_tests_script.py`.
- **Commit / push:** branch `design-polish-2`, merged to `main`.

### Chat: message times always shown
- **Date:** 2026-12-01
- **What changed:** each message shows its time, small and muted, after the sender ("Garden helper · 2:48 AM"); the full date and the agent's version stay in the tooltip, and screen readers also get the version. This also settles round 2's recorded gap: keyboard users now see the times.
- **Tests:** `MessageItem.test.tsx` (time shown, version only in the tooltip and for screen readers); frontend 331. Browser check on the mock: chat 48 of 48 (slow mock).
- **Commit / push:** branch `chat-time`, merged to `main`.

### Beta on the Gemini free tier (explicit opt-in)
- **Date:** 2026-12-01
- **Why:** the owner's decision: the open beta launches on the Gemini free tier, because Google asks for a prepayment for the paid tier. Production refused `GEMINI_TIER=free` (ADR-0006).
- **What changed:** `ALLOW_FREE_GEMINI_IN_PRODUCTION` (default false). Production runs the free tier only when it is true, and logs a warning at every start ("Gemini free tier in production: Google may use prompts and responses to improve its products and people may review them; switch to GEMINI_TIER=paid before customers"); without it the refusal names the setting. The notices people see where they type (builder, chat, knowledge, memory) come from the server's disclosure, which is the free-tier one whenever `GEMINI_TIER=free`, in production too (tested). The Privacy Policy has a "During the beta: Google's free tier" section in bold and the Gemini entry says the same; the Terms have "Do not enter personal or confidential information". Documents version `2026-12-01` (new signups record it). ADR-0006 amended; DEPLOY.md, RUNBOOK.md and `backend/.env.example` updated; "Switch to the Gemini paid tier before real customers" is the first item under "Must fix before any deployment".
- **Not done here:** the deployment itself. Nothing is deployed from this machine: set `GEMINI_TIER=free` and `ALLOW_FREE_GEMINI_IN_PRODUCTION=true` on Railway's `api` service when deploying (DEPLOY.md, part 2.1).
- **Tests:** `test_providers.py` (production refuses the free tier without the opt-in and names it, `false` also refuses, paid starts; with the opt-in it starts, warns, and the disclosure is the free-tier one; the opt-in is off by default), `legal.test.tsx` (the free-tier statements on both pages), `test_terms_acceptance.py` (versions match). Break one guard: 2 of 2 caught (opt-in ignored; warning removed). Legal browser check updated for the new wording.
- **Verification:** backend `test_providers.py`, `test_auth_settings.py`, `test_deploy.py`, `test_agent_builder.py`, `test_runtime.py`, `test_terms_acceptance.py`, ruff; frontend legal tests, lint, typecheck.
- **Commit / push:** branch `free-tier-beta`, merged to `main`.

### Beta deployed (Neon, Railway, Vercel) and a Turnstile key incident
- **Date:** 2026-12-01
- **Deployed:** website https://agently-beta-lac.vercel.app (Vercel project `agently-beta`, root `frontend`, Node 24, built from GitHub `main`, Production variables only, fork protection on); API https://api-production-2a853338.up.railway.app (Railway project `agently-beta`, services `api` and `worker`, Singapore, `backend/Dockerfile`, healthcheck `/api/health/ready`); database on Neon (PostgreSQL 18.7, pgvector 0.8.7 enabled, direct connection), migrated through `0020`. Gemini free tier with `ALLOW_FREE_GEMINI_IN_PRODUCTION=true`; `ALLOWED_ORIGINS` is the website. Secrets were passed to the CLIs through standard input and never printed or committed; the generated ones are kept outside the repository by the owner. Railway's `environment edit` command applied nothing, so service settings were made through Railway's GraphQL API; the Vercel build ran from GitHub, so nothing was uploaded from the development machine.
- **Smoke test (DEPLOY.md part 4), done from here:** readiness (database and worker ok); home, Privacy and Terms with the footer, no placeholders, free-tier wording; the client address logged from a sign-in through the website is the visitor's (forged headers ignored); security headers on a page and on `/api/auth/me`; `/api/internal/metrics` without the token and `/api/docs` answer 404. Left to the owner in a browser: signup with the human check, sign-in and the check after failures, an agent's answer, an upload processed, account deletion, uptime monitoring, a restore test.
- **Incident (2026-12-01): the Turnstile secret key was exposed briefly.** The site and secret keys were swapped in the owner's local secrets file, so the first deployment built the **secret** key into the public pages as `NEXT_PUBLIC_TURNSTILE_SITE_KEY` (and gave the API the site key as its secret). The owner rotated the secret in Cloudflare and corrected the file. Both values were set again (the site key on Vercel Production, the new secret on Railway's `api` through standard input) and both redeployed. Checked: the live signup page now carries only the site key, and the secret appears nowhere in the page or its scripts. The old secret is void after the rotation.
