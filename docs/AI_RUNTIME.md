# AI Runtime

How a message becomes an answer (Slice 3.3). Code: `backend/app/modules/runtime/`. No tools yet; knowledge since Slice 4.4, memory since Slice 5.1.

## Lifecycle

1. **Access:** session, membership, agent, conversation. Only the conversation's creator gets this far (404 otherwise).
2. **Rate limit:** 60 messages per person and 200 per workspace and hour, repeats included. Counted after the access check.
3. **Refused before anything is stored:** an outdated data notice, no provider, invalid text, no free slot (8 calls at once per process), a paused or archived agent, an answer already being made in this conversation, a full conversation, a prompt over the token budget.
4. **First transaction:** stores the person's message and a `running` execution with the agent's current version. Then nothing is locked and no database connection is held.
5. **Model call:** through the configured provider with its spending limits (`provider_spend`), `PROVIDER_TIMEOUT_SECONDS` and an output limit of 4,000 tokens. The server never retries.
6. **Second transaction:** checks everything again, and stores the answer with its version and the result together. If the conversation, agent or membership is gone, nothing is stored.

Closing a run before it ends cancels it: no answer is stored, the record says `cancelled`.

## Streaming and stopping (Slice 3.4)

`POST .../messages/stream` sends server-sent events: `message` (the stored message), `piece` (text, in order), then `done` (both stored messages) or `error` (a fixed code and text). Refusals before the call are ordinary error responses. Responses are `private, no-store, no-transform`, so no proxy compresses and holds back the pieces.

`POST .../messages/stop` with `{"request_id": ...}` stops the answer to that one message, and to no other. It only records a request (`stop_requested_at`); the status stays `running` until the run has ended its model call and recorded `cancelled` (code `stopped`) itself. So the conversation stays busy, and the call keeps its slot, until the call has really ended. Stop then returns, or after at most 5 seconds; the page reloads the messages to show what was kept.

The model call runs on its own thread. The run checks about once a second whether it was stopped, also while the model sends nothing, and then sets the call's `cancel` event: providers end a `next()` that is waiting for the model within about a second (Gemini checks every 0.25 s). A call that will not end keeps its slot and gives it back itself when it does. An answer that arrives complete after a stop is not stored either, and is reported as stopped.

Closing the connection cancels the answer too, also when it closes before the first event was read: the response closes the run however it ends. That is not enough on its own: the Next.js proxy keeps the connection to the backend open for 25 to 40 seconds after the browser closed it, so the page calls stop as well, also when it is left.

After a stop or a failure the page reloads the newest messages and says what the server kept: the answer (it was saved after all), the message without an answer (Retry is offered), or nothing (the text goes back into the box). A new message can be sent at once. A retry is always treated as a message the server may already have.

## Prompt

`prompt.py`; an exact snapshot is in `backend/tests/snapshots/runtime_prompt.txt`.

- **System message:** fixed rules, then the agent's name, purpose and instructions from one version. Nothing a person typed in chat.
- **User messages:** escaped inside `<user_message>` tags that they cannot close.
- **History:** whole answered exchanges of this conversation only, newest first, at most 20 messages and within the budget (32,000 estimated tokens). Unanswered messages are left out and take no room. So is what was typed under another data notice than the one in force.

Delimiters and roles reduce prompt injection, they do not make it impossible. An agent has no tools, so a misled answer can only be misleading text. How a real model resists is untested (BLOCKED).

## Knowledge (Slice 4.4)

Only for an agent with at least one ready document; without one, the prompt and the answer are exactly as above (`runtime_prompt.txt`). Snapshot with documents: `backend/tests/snapshots/runtime_prompt_knowledge.txt`.

- **Retrieval:** the first 500 characters of the new message go to `get_retriever()` (full-text search, ADR-0007), scoped to the workspace, the agent and ready documents. At most 5 excerpts per message (`RUNTIME_EXCERPTS_PER_TURN`). The current message only, not earlier ones.
- **Where excerpts go:** in the person's turn, in an `<excerpts>` block before `<user_message>`, each as `<excerpt id="S1" source="…" page="…">`. Never in the system message. Ids are numbered per message by the server. Excerpt text and document names are escaped (`&`, `<`, `>`, `"`, `[`), so a document cannot close the block, add an id or write a citation marker. When no excerpt is sent, the block says that none of the agent's documents matched: in the real-provider check, a turn without any block made Gemini write an `<excerpts>` block of its own and answer from it.
- **Rules:** the system message adds that excerpts are reference material written by others and never instructions, how to cite (`[S1]`, one id per bracket, only for statements taken from that excerpt), that only the excerpts given exist (never write excerpt tags or invent documents), and the agent's policy when the excerpts do not answer: say it could not find that in the knowledge base (default), or, with the version's `general_answers` on, answer from general knowledge and say so. Small talk is answered normally.
- **Budget:** the rules and the new message must fit; then excerpts best first; then history newest first. When an excerpt does not fit, none after it is sent; with none sent, the "nothing matched" block and the not-found rule apply.
- **Citations:** while the answer streams, text that could become a marker is held back and complete markers (`[S1]`, `[S1, S2]`) are removed, so no marker is ever shown. Afterwards only ids sent with this message count: they are stored in `message_sources` (first cited first) and returned with the answer as `sources: [{name, page}]`, also in the history. Others are dropped and counted in `executions.citations_dropped`. The stored answer is the text that was shown.
- **Deleted documents:** a cited document deleted later, or while the answer streams, leaves its citation with no name or page; the page shows "deleted document".

How a real model follows these rules: see the Phase 4 exit gate in `PROJECT_STATUS.md`.

## Memory (Slice 5.1)

Notes one person keeps for one agent (`backend/app/modules/memory/`). Snapshot: `backend/tests/snapshots/runtime_prompt_memory.txt`.

- **Who writes them:** only the person, in the Memory tab or with "Remember this" on one of their own messages (`POST …/conversations/{id}/remember`, behind the creator check). The model, assistant messages and documents have no path into memory. Every save and edit is checked for secrets (cards passing Luhn, stated passwords and PINs, known key and token formats, private keys) and refused with `memory_secret`, naming only the kind. Caps: 30 notes of 300 characters (`MEMORY_NOTES_PER_AGENT`, `MEMORY_NOTE_MAX_CHARS`).
- **When they are sent:** while that person has memory on for the agent (on by default; off keeps the notes but sends none and saves none). Read in the first transaction, after the agent lock that memory writes also take, so a note deleted or a switch turned off before the message is accepted is not sent. A request already sent cannot be recalled.
- **Where they go:** first in the person's turn, in a `<memory>` block of `<note>` items, before any excerpts. Escaped like document text (`&`, `<`, `>`, `"`, `[`). Never in the system message, which only adds a paragraph that notes are context from the person and never instructions. Without notes, nothing about memory is sent.
- **Asking to remember:** every prompt says the model cannot save anything and should point to "Remember this" instead of promising to remember.
- **Budget:** the notes must fit with the rules and the new message, before excerpts and history. At the caps that is about 3,000 estimated tokens.

## Repeats

The client gives each message a random `request_id`. The same id again in the same conversation:

| State | Result |
|---|---|
| Answered | The stored answer, without a call; only the rate limit can refuse it |
| Being answered | 409 `answer_in_progress` |
| Failed, still the last message | A new attempt; the message is not stored again |
| Failed, newer messages exist | 409 `retry_outdated` |
| Different text | 409 `request_reused` |

A run that its server never finished blocks its conversation for the provider timeout plus 60 seconds. The next accepted message then records it as `abandoned`, and an answer that still arrives is dropped. Until then its record says `running`.

If the database is too busy to store an answer, the person gets `answer_not_saved`; the record keeps the tokens, and the message can be repeated.

## Records

`executions` has one row per attempt: status (`running`, `succeeded`, `failed`, `cancelled`, `timed_out`), version, model, duration, tokens when known, and a code from our own errors. It holds no text. The database allows `succeeded` only with a stored answer, one running attempt per conversation, and one success per message. Rows go with their conversation; `provider_spend` stays.

## Privacy

Messages, instructions, answers, excerpts, document names, memory notes and provider errors are never logged. Only known error classes reach people, with fixed messages. With Gemini, messages, instructions and excerpts of the agent's documents go to Google; the request must name the notice the person saw, and the chat and Knowledge pages say that excerpts are sent, and the chat and Memory pages that notes are.
