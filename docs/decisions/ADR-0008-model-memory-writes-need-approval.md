# ADR-0008: The model writes memory only through save_memory_note, with the person's approval

- **Status:** Accepted (owner's autonomous-run brief, 2026-11-29; built in Slice 5.4)
- **Date:** 2026-11-29

## Context

Slice 5.1 made memory person-written only: no model-written or model-suggested notes, so excerpts and model output have no path into memory (PRD MEM-1 "explicit"). Slice 5.4 adds approvals for sensitive tools, and the owner asked for one production sensitive tool that proposes a memory note.

Memory reaches the model on every message of that person with that agent. A note written from hostile text (a document, a tool result, a model misled by either) would steer every later conversation, so a model write needs a stronger gate than a person's own edit.

## Decision

1. **`save_memory_note` is the only way the model can write memory.** No other tool, prompt or route lets model output become a note.
2. **Every call needs the explicit approval of the person who owns the conversation,** through the approval workflow: the answer pauses, the person sees the exact note as plain text, and approves or denies it once, within `TOOL_APPROVAL_MINUTES` (10). The note saved is exactly the one approved (bound by fingerprint). Nobody else, workspace owners included, can approve it.
3. **It saves through the memory service like a typed note:** the same secret check, caps (30 notes of 300 characters), memory on/off switch, agent lock and privacy (the note belongs to that person and that agent). A proposal that could not be saved (memory off, full, a secret, too long) is refused at once without asking.
4. **It is off unless a member enables it on the agent.** When it is offered, the prompt tells the model it may propose notes that the person must approve; otherwise the Slice 5.1 rule stays (point to "Remember this").

## Consequences

- MEM-1 still holds: memory stays explicit, because a note exists only if the person approved that exact text.
- A person can be asked to approve hostile text. The card shows the text as it would be saved, and nothing is saved without a click.
- Approvals are recorded (`tool_approvals`: who, when, outcome; the note text is removed once decided), and every saved note is an ordinary note the person can see, edit and delete in the Memory tab.

## Alternatives considered

- Keep memory person-only (Slice 5.1): simplest, but the owner asked for one sensitive tool that proves the approval workflow on something real.
- Let the model write notes without approval and show them afterwards: a hostile note would already be in the next prompt.
- Let workspace owners approve for members: notes are private to their person (Slice 5.1), so only that person may decide.
