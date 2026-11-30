"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { buttonClass, dangerButtonClass, primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { AgentMissing } from "@/features/agents/AgentMissing";
import { noticeText } from "@/features/agents/disclosure";
import { agentPath, chatPath, memoryPath } from "@/features/agents/paths";
import { useAgent } from "@/features/agents/useAgent";
import { useBuilder } from "@/features/agents/useBuilder";
import { formatTime } from "@/features/chat/time";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, apiSend, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import type { Memory, Note } from "./types";
import { Loading } from "@/components/Skeleton";

const textClass = "break-words whitespace-pre-wrap";
const CONFIRM_WORD = "delete";

type State =
  { kind: "loading" } | { kind: "ready"; memory: Memory } | { kind: "error"; message: string };

type Props = { workspaceId: string; agentId: string };

/** The caller's own notes for one agent; nobody else sees them. Shown as the server has them. */
export function MemoryView({ workspaceId, agentId }: Props) {
  const router = usePageRouter();
  const { state: agentState, load: loadAgent } = useAgent(workspaceId, agentId);
  const { disclosure } = useBuilder(workspaceId);
  const path = memoryPath(workspaceId, agentId);
  const [state, setState] = useState<State>({ kind: "loading" });
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [typed, setTyped] = useState("");

  const failed = useCallback(
    (caught: unknown, prefix = "") => {
      if (caught instanceof ApiError && caught.status === 401) router.replace("/login");
      else setError(`${prefix}${errorMessage(caught)}`);
    },
    [router],
  );

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const { data } = await apiFetch<Memory>(path, { cache: "no-store" });
      setState({ kind: "ready", memory: data });
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) router.replace("/login");
      else setState({ kind: "error", message: errorMessage(caught) });
    }
  }, [path, router]);

  useEffect(() => {
    void load();
  }, [load]);

  /** Runs one change; the list is read again from the server afterwards. */
  async function run(change: () => Promise<unknown>, done: string, prefix = ""): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setStatus("");
    try {
      await change();
    } catch (caught) {
      failed(caught, prefix);
      setBusy(false);
      return false;
    }
    // The change is made: a failed read must not make it look failed, or it would be repeated.
    try {
      const { data } = await apiFetch<Memory>(path, { cache: "no-store" });
      setState({ kind: "ready", memory: data });
      setStatus(done);
    } catch (caught) {
      failed(caught, `${done.slice(0, -1)}, but the list could not be read again. `);
    } finally {
      setBusy(false);
    }
    return true;
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) {
      setError("Write a note first.");
      return;
    }
    const saved = await run(
      () => apiSend<Note>("POST", `${path}/notes`, { text: draft }),
      "The note was saved.",
    );
    if (saved) setDraft("");
  }

  async function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    const saved = await run(
      () =>
        apiSend<Note>("PATCH", `${path}/notes/${encodeURIComponent(editing.id)}`, {
          text: editing.text,
        }),
      "The note was changed.",
    );
    if (saved) setEditing(null);
  }

  async function remove(note: Note) {
    if (!window.confirm("Delete this note? The agent stops seeing it from your next message.")) {
      return;
    }
    await run(
      () =>
        apiFetch(`${path}/notes/${encodeURIComponent(note.id)}`, {
          method: "DELETE",
        }),
      "The note was deleted.",
      "The note was not deleted. ",
    );
  }

  async function removeAll(event: FormEvent) {
    event.preventDefault();
    if (typed !== CONFIRM_WORD) return;
    const done = await run(
      () => apiFetch(`${path}/notes`, { method: "DELETE" }),
      "All your notes for this agent were deleted.",
      "Your notes were not deleted. ",
    );
    if (done) setTyped("");
  }

  async function toggle(enabled: boolean) {
    await run(
      () => apiSend<Memory>("PUT", `${path}/settings`, { enabled }),
      enabled ? "Memory is on." : "Memory is off. Your notes are kept but not used.",
    );
  }

  if (agentState.kind === "loading") return <Loading label="Loading…" />;
  if (agentState.kind === "workspace missing") return <WorkspaceMissing />;
  if (agentState.kind === "missing") return <AgentMissing workspaceId={workspaceId} />;
  if (agentState.kind === "error") {
    return <ErrorRetry message={agentState.message} onRetry={loadAgent} />;
  }
  const { agent } = agentState;
  const notice = disclosure !== null ? noticeText(disclosure, "memory") : "";

  return (
    <div className="flex flex-col gap-6">
      <Link href={agentPath(workspaceId, agentId)} className="self-start text-sm text-muted underline hover:text-fg">
        Back to {agent.name}
      </Link>
      <PageHeading title={`Memory for ${agent.name}`} className={textClass}>
        Your memory for {agent.name}
      </PageHeading>
      <p>
        Short notes about you that this agent keeps in mind in every conversation, such as how you
        like answers. Only you can see them, change them or delete them: nobody else in the
        workspace can, owners included.
      </p>
      {notice && (
        <p role="note" id="memory-notice" className="rounded-md border border-line bg-subtle px-3 py-2 text-sm">
          {notice}
        </p>
      )}
      <p role="status" aria-live="polite">
        {status}
      </p>
      {error && <p role="alert">{error}</p>}
      {state.kind === "loading" && <p>Loading your notes…</p>}
      {state.kind === "error" && <ErrorRetry message={state.message} onRetry={load} />}
      {state.kind === "ready" && (
        <Ready
          memory={state.memory}
          workspaceId={workspaceId}
          agentId={agentId}
          busy={busy}
          notice={notice}
          draft={draft}
          setDraft={setDraft}
          editing={editing}
          setEditing={setEditing}
          typed={typed}
          setTyped={setTyped}
          onAdd={add}
          onSaveEdit={saveEdit}
          onRemove={remove}
          onRemoveAll={removeAll}
          onToggle={toggle}
          blocked={disclosure === null}
        />
      )}
    </div>
  );
}

type ReadyProps = {
  memory: Memory;
  workspaceId: string;
  agentId: string;
  busy: boolean;
  notice: string;
  blocked: boolean;
  draft: string;
  setDraft: (text: string) => void;
  editing: { id: string; text: string } | null;
  setEditing: (editing: { id: string; text: string } | null) => void;
  typed: string;
  setTyped: (text: string) => void;
  onAdd: (event: FormEvent) => void;
  onSaveEdit: (event: FormEvent) => void;
  onRemove: (note: Note) => void;
  onRemoveAll: (event: FormEvent) => void;
  onToggle: (enabled: boolean) => void;
};

function Ready(props: ReadyProps) {
  const { memory, busy, editing } = props;
  const full = memory.notes.length >= memory.max_notes;
  const canAdd = memory.enabled && !full && !props.blocked;

  return (
    <>
      <section aria-labelledby="switch-heading" className="flex flex-col gap-2">
        <h2 id="switch-heading" className="text-lg font-semibold">
          Memory is {memory.enabled ? "on" : "off"}
        </h2>
        <p>
          {memory.enabled
            ? "Your notes go with every message you send to this agent."
            : "Your notes are kept, but the agent does not see them and no new ones can be saved."}
        </p>
        <button
          type="button"
          onClick={() => props.onToggle(!memory.enabled)}
          aria-disabled={busy}
          className={`self-start ${buttonClass}`}
        >
          {memory.enabled ? "Turn memory off" : "Turn memory on"}
        </button>
      </section>

      <form onSubmit={props.onAdd} className="flex flex-col gap-2" aria-labelledby="add-heading">
        <h2 id="add-heading" className="text-lg font-semibold">
          Add a note
        </h2>
        <label htmlFor="memory-note">Note</label>
        <textarea
          id="memory-note"
          value={props.draft}
          maxLength={memory.max_chars}
          rows={3}
          disabled={!canAdd}
          aria-describedby={`memory-count${props.notice ? " memory-notice" : ""}`}
          onChange={(event) => props.setDraft(event.target.value)}
        />
        <p id="memory-count" className="text-sm text-muted">
          {props.draft.length} of {memory.max_chars} characters · {memory.notes.length} of{" "}
          {memory.max_notes} notes
          {full && ". Delete a note to add another."}
          {!memory.enabled && ". Turn memory on to add notes."}
        </p>
        <button
          type="submit"
          aria-disabled={!canAdd || busy}
          disabled={!canAdd}
          className={primaryButtonClass}
        >
          Save note
        </button>
      </form>

      <section aria-labelledby="notes-heading" className="flex flex-col gap-4">
        <h2 id="notes-heading" className="text-lg font-semibold">
          Your notes
        </h2>
        {memory.notes.length === 0 && (
          <p>
            No notes yet. Write one above, or use “Remember this” under one of your messages in a
            chat with this agent.
          </p>
        )}
        {memory.notes.length > 0 && (
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {memory.notes.map((note, index) => (
              <li key={note.id} className="flex flex-col gap-2 px-5 py-4">
                {editing?.id === note.id ? (
                  <form onSubmit={props.onSaveEdit} className="flex flex-col gap-2">
                    <label htmlFor={`edit-${note.id}`}>Edit note {index + 1}</label>
                    <textarea
                      id={`edit-${note.id}`}
                      value={editing.text}
                      maxLength={memory.max_chars}
                      rows={3}
                      onChange={(event) =>
                        props.setEditing({
                          id: note.id,
                          text: event.target.value,
                        })
                      }
                    />
                    <div className="flex gap-2">
                      <button type="submit" aria-disabled={busy} className={buttonClass}>
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => props.setEditing(null)}
                        className={buttonClass}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <span className={textClass}>{note.text}</span>
                    <span className="text-sm text-muted">
                      Saved {formatTime(note.created_at)}
                      {note.from_conversation && (
                        <>
                          {" "}
                          from{" "}
                          <Link
                            href={chatPath(
                              props.workspaceId,
                              props.agentId,
                              note.from_conversation,
                            )}
                            className="underline"
                          >
                            a conversation
                          </Link>
                        </>
                      )}
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => props.setEditing({ id: note.id, text: note.text })}
                        aria-label={`Edit note ${index + 1}`}
                        className={buttonClass}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => props.onRemove(note)}
                        aria-label={`Delete note ${index + 1}`}
                        className={dangerButtonClass}
                      >
                        Delete
                      </button>
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {memory.notes.length > 0 && (
        <form
          onSubmit={props.onRemoveAll}
          className="flex flex-col gap-2"
          aria-labelledby="delete-all-heading"
        >
          <h2 id="delete-all-heading" className="text-lg font-semibold">
            Delete all notes
          </h2>
          <label htmlFor="delete-all-confirm">
            This deletes all {memory.notes.length} of your notes for this agent for good. Type{" "}
            {CONFIRM_WORD} to confirm.
          </label>
          <input
            id="delete-all-confirm"
            value={props.typed}
            autoComplete="off"
            onChange={(event) => props.setTyped(event.target.value)}
          />
          <button
            type="submit"
            disabled={props.typed !== CONFIRM_WORD || busy}
            className={dangerButtonClass}
          >
            Delete all notes
          </button>
        </form>
      )}
    </>
  );
}
