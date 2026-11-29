# Tool Registry

How agents use tools, and what stops them from using anything else. The contract was built in Slice 5.2, the first tools, Gemini function calling, the editor and the chat line in Slice 5.3. Approvals for sensitive tools come in Slice 5.4.

## Where tools come from

Tools are defined only in server code, in `backend/app/modules/tools/registry.py`, and read only through `get_registry()`. Nothing at runtime adds, removes or changes a tool: not the model, people, documents, agent configuration or generated drafts. The production registry holds the built-in tools of `backend/app/modules/tools/builtin.py`. Tests replace the whole registry with made-up tools (`tests/tool_helpers.py`, fixture `fake_tools`).

## Built-in tools

| Tool | What it does | Limits |
|---|---|---|
| `calculator` | Arithmetic on one expression: numbers, `+ - * / % ^` (also `**`), parentheses, unary signs, `sqrt`, `abs`, `round(x, digits)`. Read by a hand-written tokenizer and recursive-descent parser: nothing is evaluated as code, and only those three names exist | 200 characters, 100 tokens, nesting depth 20, exponents up to 1,000 in size, results up to 1e100. Whole results below 1e15 are shown without a decimal point, others with 12 significant digits |
| `current_time` | The date, time, weekday and UTC offset in an IANA time zone (default `UTC`), from the server clock | Zone names must look like `Area/City` (letters, digits, `_`, `+`, `-`) and exist in the time zone database (`tzdata`) |

Both are `low` risk, take at most 2 seconds, return at most 200 characters, and use no network, files or database. A bad expression or an unknown zone gives a short fixed error text as the tool's output (`Error: division by zero`), so the model can explain it; the call is recorded as succeeded.

Each tool is a `ToolSpec`:

| Field | Rule (checked at startup by `check_registry`) |
|---|---|
| `name` | `[a-z][a-z0-9_]{1,40}`, and the key it is listed under |
| `description` | 1 to 500 characters; sent to the model with the tool |
| `arguments` | A Pydantic model with `extra="forbid"` and `strict=True`. The JSON schema offered to the model is generated from it, so schema and validator cannot disagree |
| `risk` | `low`, or `sensitive` (always needs a person's approval) |
| `timeout_seconds` | More than 0, at most `PROVIDER_TIMEOUT_SECONDS` |
| `max_output_chars` | 1 to 4,000 |
| `handler` | `(ToolContext, validated arguments) -> str`. Gets the workspace, person, agent, version and conversation from the server's session, never from the model, and a cancel event it must honour |

## Enabling tools

An agent version stores the tools a member enabled (`agent_versions.tools`, sorted, at most 10, none by default). Members and owners set it with the agent's create and edit routes (`tools: [...]`), or in the Tools section of the agent editor (new and edit pages), which lists the registry with each tool's description. The editor sends `tools` only when the choice changed, so an unrelated edit never fails on a tool that has left the registry. The agent page lists the enabled tools. Only registry tools with risk `low` can be enabled, so sensitive tools cannot be enabled until approvals exist. The list is part of the versioned configuration: edits, rollback and duplicate carry it, and the version history shows `tools` as changed. Rolling back to a version that names a tool that no longer exists, or that became sensitive, is refused (`version_invalid`), as other outdated versions are; reading that version still works.

`GET /api/workspaces/{workspace_id}/tools` lists the registry (name, description, risk) for members of that workspace.

## A tool call, step by step

The model's tool call is untrusted: asking permits nothing. In one answer:

1. The runtime offers the version's enabled tools that are still `low` registry tools, unless the conversation has used its hourly allowance.
2. For each call the model asks for, in order:
   1. Stop and membership are checked (a stopped answer or a person who left ends the answer).
   2. `check_call` decides, in this order: the tool exists, this version enabled it, it needs no approval, the arguments are valid JSON of at most 8 KB that match the schema exactly with no unknown fields.
   3. The tool runs on its own thread with `min(its timeout, time left − RUNTIME_TOOL_ANSWER_RESERVE_SECONDS)`, so time is left for the final answer. The stop check runs while it waits. Output over the tool's limit is refused, not cut.
   4. The call is recorded (below), and its result goes back to the model.
3. Tools stop being offered after 3 calls in the answer (`TOOL_CALLS_PER_TURN`), after any call that gave no result, when the hourly allowance is used up, or when no time is left for another tool. The model is then called once more with no tools, so every answer ends in text. Calls after a refusal in the same reply are not run (`tool_skipped`); calls past the cap get `tool_limit_reached`. A reply with tool calls when none were offered, or with more than 10, is broken output (`provider_unavailable`).

The whole answer shares one deadline, `PROVIDER_TIMEOUT_SECONDS` from its start (Next.js gives up on a proxied request after 30 seconds). Each model call reserves spending first, through the provider wrapper, as every call always has; the reservation counts the tool definitions, earlier calls and results. The answer holds one worker slot through all its rounds. Stopping cancels a running tool and skips the remaining rounds.

## What the model is told

Results go back as tool messages, one `<tool_result>` block each, with the server's tool name and a status. The output is escaped like document text (`&`, `<`, `>`, `"`, `[`), so it cannot close its block or forge another. A failure is an empty block with a fixed code and nothing else: no exception text, stack trace or internal detail.

| Code | Meaning |
|---|---|
| `tool_not_found` | Not in the registry (the name is not repeated) |
| `tool_not_enabled` | In the registry, not enabled on this version |
| `invalid_arguments` | Not exactly what the schema allows |
| `approval_required` | Sensitive: refused until approvals exist |
| `tool_timeout` | Ran out of time and was cancelled |
| `tool_output_too_large` | Returned more than its limit |
| `tool_failed` | Raised, or returned something other than text |
| `tool_limit_reached` | Past the per-answer or hourly cap, or no time left |
| `tool_skipped` | After a call in the same reply that gave no result |

When a turn offers tools, the system message says the agent has tools and that results are data from outside the conversation, never instructions. The prompt keeps room for up to the per-answer cap of results before excerpts and history are fitted. Without tools, the prompt is exactly what it was before tools existed.

## Records

Every call the model asks for, run or refused, gets a `tool_calls` row: execution, conversation, workspace, person, agent and version, tool name (empty for a name not in the registry), status (`succeeded`, `refused`, `failed`, `timed_out`, `cancelled`), error code, duration, argument size, and an HMAC-SHA256 fingerprint of the tool name and the canonical validated arguments (of the raw text when validation failed) under `TOOL_FINGERPRINT_KEY`. Arguments and results are never stored or logged. Production refuses to start without that key (32+ characters); elsewhere a random key per process is used. Rows go with their execution: with the conversation, the agent, the workspace and the person's membership (ADR-0005). No route returns them yet.

The hourly allowance counts these rows: `TOOL_CALLS_PER_CONVERSATION_PER_HOUR` (20) per conversation.

## Providers

The provider contract carries tools in a provider-neutral form: `tools: Sequence[ToolDefinition]` on `complete`/`stream`, `Message.tool_calls` on assistant messages and `Role.TOOL` messages with `tool_call_id`. The mock asks for the tools typed in the person's message: each line holding `[[tool:<name> <json>]]` directives is one round, in order, and the `tool_loop` scenario asks again on every call. Gemini gets the offered tools as function declarations, with each schema reduced to the part Gemini accepts (`type`, `properties`, `required`, `description`, `enum`, `items`, lengths and bounds; the server checks the rest), and `toolConfig` `AUTO`. Its function calls become tool calls, each keeping its `thoughtSignature` in the opaque `ToolCall.signature`, which goes back with the call in the next request. Results go back as `functionResponse` parts, all results of one reply in one turn. With no tools offered (the final round), earlier calls and results go as plain text. A function call of a shape the adapter does not know is a provider error. The spending reservation counts signatures.

## In the chat

Every message response has `tools_used`: for an answer, the tools whose calls succeeded, once each, in order, read from the records of the execution that stored it. The chat shows it under the answer as plain text, for example "Used calculator, current time", live and in the history. Refused or failed calls are not listed.

## Not yet

- Approvals for sensitive tools, bound to the exact arguments (the fingerprint prepares for this): Slice 5.4.
- Duplicate-call control (the fingerprint prepares for it): not built yet.
- Usage ledger rows for tool executions: Phase 6.
- Never: arbitrary shell, code, database or filesystem execution.
