"use client";

import Link from "next/link";
import {
  type FormEvent,
  Fragment,
  type KeyboardEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import { buttonClass, dangerButtonClass, linkButtonClass, primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { AgentMissing } from "@/features/agents/AgentMissing";
import { noticeText } from "@/features/agents/disclosure";
import { chatPath, chatsPath, memoryPath, sourcesPath } from "@/features/agents/paths";
import { toolLabel } from "@/features/agents/tools";
import { useAgent } from "@/features/agents/useAgent";
import { useBuilder } from "@/features/agents/useBuilder";
import { SOURCES_PAGE, type SourcePage } from "@/features/knowledge/types";
import type { Memory } from "@/features/memory/types";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, apiSend, errorMessage, NetworkError } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import { StreamBrokenError, streamEvents, streamMessage } from "./stream";
import { formatTime } from "./time";
import type { Approval, ChatMessage, MessagePage, Source } from "./types";
import { Loading } from "@/components/Skeleton";

const MAX_CHARACTERS = 8_000;
const textClass = "break-words whitespace-pre-wrap";

type History =
  | { kind: "loading" }
  | { kind: "ready"; messages: ChatMessage[]; nextBefore: number | null }
  | { kind: "missing" }
  | { kind: "error"; message: string };

/**
 * The message being answered, until the answer is complete, refused, stopped or failed. Its text
 * is shown as it arrives; nothing here is HTML.
 */
type Pending = {
  requestId: string;
  content: string;
  phase: "sending" | "generating" | "stopping";
  text: string;
  /** Whether the server has the message: then it is in the list, and only the answer is missing. */
  stored: boolean;
};

/** How the last answer ended. Shown until the next message is sent. */
type Outcome = { text: string; alert: boolean };

const STATUS: Record<Pending["phase"], string> = {
  sending: "Sending…",
  generating: "The agent is answering…",
  stopping: "Stopping…",
};
const STOPPED = "Stopped. No answer was saved.";

function merge(messages: ChatMessage[], added: ChatMessage[]): ChatMessage[] {
  const byId = new Map(messages.map((message) => [message.id, message]));
  for (const message of added) byId.set(message.id, message);
  return [...byId.values()].sort((a, b) => a.sequence - b.sequence);
}

function mergeApprovals(approvals: Approval[], added: Approval[]): Approval[] {
  const byId = new Map(approvals.map((approval) => [approval.id, approval]));
  for (const approval of added) byId.set(approval.id, approval);
  return [...byId.values()];
}

/** Whether it belongs to the answer that waits now, as the server says. */
const waitingFor = (approval: Approval) => approval.waiting;

const DECIDED: Record<Approval["status"], string> = {
  pending: "Waiting for your decision",
  approved: "Approved",
  denied: "Denied",
  expired: "Expired",
};

/** What could make the last message worth repeating: it was the person's, and is unanswered. */
function unanswered(messages: ChatMessage[]): ChatMessage | null {
  const last = messages.at(-1);
  return last?.role === "user" && last.request_id ? last : null;
}

type Props = { workspaceId: string; agentId: string; conversationId: string };

export function ChatView({ workspaceId, agentId, conversationId }: Props) {
  const router = usePageRouter();
  const { state: agentState, load: loadAgent, refresh: refreshAgent } = useAgent(
    workspaceId,
    agentId,
  );
  const { builder, disclosure, load: loadBuilder } = useBuilder(workspaceId);
  const path = chatPath(workspaceId, agentId, conversationId);
  const [history, setHistory] = useState<History>({ kind: "loading" });
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  // From sending until what happened is shown: nothing else may be sent meanwhile.
  const busy = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const answering = useRef<string | null>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  // Whether excerpts of the agent's documents go with each message: the notice then says so.
  const [hasDocuments, setHasDocuments] = useState(false);
  // Checked when the page opens and after every answer, as documents may become ready meanwhile.
  const [answers, setAnswers] = useState(0);

  useEffect(() => {
    let current = true;
    apiFetch<SourcePage>(`${sourcesPath(workspaceId, agentId)}?limit=${SOURCES_PAGE}`, {
      cache: "no-store",
    })
      .then(({ data }) => {
        if (current) setHasDocuments(data.items.some((source) => source.status === "ready"));
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [workspaceId, agentId, answers]);

  // The person's own memory for this agent: whether "Remember this" is offered, what the notice
  // says, and how many notes were saved from this conversation. Read again after each save.
  const [memory, setMemory] = useState<Memory | null>(null);
  const [memoryReads, setMemoryReads] = useState(0);
  const [remembering, setRemembering] = useState<{ sequence: number; text: string } | null>(null);
  const [rememberError, setRememberError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleteNotes, setDeleteNotes] = useState(false);
  // Sensitive tool calls of this conversation: cards to decide, and what was decided.
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [deciding, setDeciding] = useState<string | null>(null);
  // What the waiting answer had shown before it paused: kept on screen, and continued.
  const [waitingText, setWaitingText] = useState("");

  // A failed read only hides "Remember this" and the delete-notes option; the chat still works.
  useEffect(() => {
    let current = true;
    apiFetch<Memory>(memoryPath(workspaceId, agentId), { cache: "no-store" })
      .then(({ data }) => {
        if (current) setMemory(data);
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, [workspaceId, agentId, memoryReads]);

  const load = useCallback(async () => {
    setHistory({ kind: "loading" });
    try {
      const { data } = await apiFetch<MessagePage>(`${path}/messages`, { cache: "no-store" });
      setHistory({ kind: "ready", messages: data.items, nextBefore: data.next_before });
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) router.replace("/login");
      else if (status === 404 || status === 422) setHistory({ kind: "missing" });
      else setHistory({ kind: "error", message: errorMessage(error) });
    }
  }, [path, router]);

  useEffect(() => {
    void load();
  }, [load]);

  /** A failed read only hides the cards; the server still refuses what is not allowed. */
  const loadApprovals = useCallback(async () => {
    try {
      const { data } = await apiFetch<{ items: Approval[]; waiting_text: string | null }>(
        `${path}/approvals`,
        { cache: "no-store" },
      );
      setApprovals(data.items);
      setWaitingText(data.waiting_text ?? "");
    } catch {
      // Keep what is shown.
    }
  }, [path]);

  useEffect(() => {
    void loadApprovals();
  }, [loadApprovals]);

  /**
   * Tells the server too: a proxy may keep the connection open after the browser closed it.
   * Only the answer to this message is stopped; the server replies once it has ended.
   */
  const stopOnServer = useCallback(
    (requestId: string, keepalive = false) =>
      fetch(`/api${path}/messages/stop`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request_id: requestId }),
        keepalive,
      }).catch(() => undefined),
    [path],
  );

  // Leaving the page stops the answer: the server then saves none.
  useEffect(
    () => () => {
      if (!controller.current || !answering.current) return;
      controller.current.abort();
      void stopOnServer(answering.current, true);
    },
    [stopOnServer],
  );

  /** The newest messages, without hiding the ones shown meanwhile. Null if they could not be read. */
  const refreshLatest = useCallback(async (): Promise<ChatMessage[] | null> => {
    try {
      const { data } = await apiFetch<MessagePage>(`${path}/messages`, { cache: "no-store" });
      setHistory((now) =>
        now.kind === "ready" ? { ...now, messages: merge(now.messages, data.items) } : now,
      );
      return data.items;
    } catch {
      return null;
    }
  }, [path]);

  const add = useCallback((messages: ChatMessage[]) => {
    setHistory((now) =>
      now.kind === "ready" ? { ...now, messages: merge(now.messages, messages) } : now,
    );
  }, []);

  if (agentState.kind === "loading" || history.kind === "loading") {
    return <Loading label="Loading conversation…" />;
  }
  if (agentState.kind === "workspace missing") return <WorkspaceMissing />;
  if (agentState.kind === "missing") return <AgentMissing workspaceId={workspaceId} />;
  if (agentState.kind === "error") {
    return <ErrorRetry message={agentState.message} onRetry={loadAgent} />;
  }
  if (history.kind === "missing") return <ConversationMissing {...{ workspaceId, agentId }} />;
  if (history.kind === "error") {
    return <ErrorRetry message={history.message} onRetry={() => void load()} />;
  }

  const { agent } = agentState;
  const messages = history.messages;
  const running = pending !== null;
  const available = builder === "available" && disclosure !== null;
  const waiting = approvals.filter(waitingFor);
  const canSend = agent.status === "active" && available && waiting.length === 0;
  const repeatable = pending === null && waiting.length === 0 ? unanswered(messages) : null;
  const undecided = waiting.some((approval) => approval.status === "pending");

  /** What the server says that may change what can be done next. */
  function react(error: ApiError) {
    if (error.code === "disclosure_changed") void loadBuilder();
    if (error.code === "agent_paused" || error.code === "agent_archived") void refreshAgent();
  }

  /**
   * After a stop or a failure, show what the server actually kept rather than guess: the
   * answer may have been saved, or the message may not have been.
   */
  async function showWhatWasKept(requestId: string, content: string, ended: Outcome) {
    const latest = await refreshLatest();
    setPending(null);
    busy.current = false;
    answering.current = null;
    if (latest === null) {
      setOutcome({ ...ended, text: `${ended.text} Reload the page to see what was saved.` });
      return;
    }
    const question = latest.find((message) => message.request_id === requestId);
    const answered = question && latest.some((m) => m.sequence === question.sequence + 1);
    if (answered) {
      setOutcome({ text: "The answer was saved after all.", alert: false });
    } else if (question) {
      setOutcome(ended);
    } else {
      setDraft((now) => now || content);
      setOutcome({ ...ended, text: `${ended.text} Your message was not saved: it is back below.` });
    }
  }

  /** ``stored``: whether the server may already have this message, as for every retry. */
  async function send(requestId: string, content: string, stored: boolean) {
    if (busy.current || disclosure === null) return;
    busy.current = true;
    answering.current = requestId;
    const abort = new AbortController();
    controller.current = abort;
    setOutcome(null);
    setPending({ requestId, content, phase: "sending", text: "", stored });
    let answered = false;
    let waited = false;
    let failure: string | null = null;
    let refused: ApiError | null = null;
    try {
      await streamMessage(
        `${path}/messages/stream?disclosure=${disclosure}`,
        { request_id: requestId, content },
        abort.signal,
        (event) => {
          if (event.type === "message") {
            add([event.message]);
            setPending((now) =>
              now && now.requestId === requestId ? { ...now, phase: "generating", stored: true } : now,
            );
          } else if (event.type === "piece") {
            setPending((now) =>
              now && now.requestId === requestId ? { ...now, text: now.text + event.text } : now,
            );
          } else if (event.type === "done") {
            add([event.answer.message, event.answer.answer]);
            answered = true;
          } else if (event.type === "approval") {
            add([event.message]);
            setApprovals((now) => mergeApprovals(now, event.approvals));
            setPending((now) => {
              if (now && now.requestId === requestId) setWaitingText(now.text);
              return now;
            });
            waited = true;
          } else {
            failure = event.message;
          }
        },
      );
    } catch (error) {
      if (abort.signal.aborted) {
        // Stopped: stopAnswer shows the outcome once the server has stopped too.
      } else if (error instanceof ApiError && error.status === 401) {
        router.replace("/login");
      } else if (error instanceof ApiError && error.status < 500 && !stored) {
        refused = error;
      } else {
        failure =
          error instanceof StreamBrokenError || error instanceof NetworkError
            ? new StreamBrokenError().message
            : errorMessage(error);
        if (error instanceof ApiError) react(error);
      }
    } finally {
      controller.current = null;
    }
    if (abort.signal.aborted) return;
    if (answered || waited || refused || failure === null) {
      setPending(null);
      busy.current = false;
      answering.current = null;
    }
    if (waited) {
      setOutcome({ text: "The agent asks for your approval before it goes on.", alert: false });
    } else if (answered) {
      setAnswers((count) => count + 1);
      setOutcome({ text: "Answer complete.", alert: false });
    } else if (refused) {
      // A new message refused before anything was stored: the text goes back where it was typed.
      setDraft((now) => now || content);
      setOutcome({ text: errorMessage(refused), alert: false });
      react(refused);
      if (refused.status === 404) void load();
      composer.current?.focus();
    } else if (failure !== null) {
      await showWhatWasKept(requestId, content, { text: failure, alert: true });
    }
  }

  async function decide(approval: Approval, approve: boolean) {
    if (deciding !== null) return;
    setDeciding(approval.id);
    try {
      const { data } = await apiSend<Approval>(
        "POST",
        `${path}/approvals/${encodeURIComponent(approval.id)}/decision`,
        { approve },
      );
      const next = mergeApprovals(approvals, [data]);
      setApprovals(next);
      setOutcome({ text: approve ? "Approved." : "Denied.", alert: false });
      // The last decision of an answer lets it go on.
      if (!next.some((item) => waitingFor(item) && item.status === "pending")) {
        void continueAnswer();
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setOutcome({ text: errorMessage(error), alert: true });
      void loadApprovals();
    } finally {
      setDeciding(null);
    }
  }

  /** Streams the rest of the answer that waited, like a new answer, and stops the same way. */
  async function continueAnswer() {
    const question = messages.findLast((message) => message.role === "user");
    if (busy.current || disclosure === null || !question?.request_id) return;
    const requestId = question.request_id;
    busy.current = true;
    answering.current = requestId;
    const abort = new AbortController();
    controller.current = abort;
    setOutcome(null);
    setPending({
      requestId,
      content: question.content,
      phase: "generating",
      text: waitingText,
      stored: true,
    });
    let answered = false;
    let failure: string | null = null;
    try {
      await streamEvents(
        `${path}/approvals/continue?disclosure=${disclosure}`,
        null,
        abort.signal,
        (event) => {
          if (event.type === "piece") {
            setPending((now) =>
              now && now.requestId === requestId ? { ...now, text: now.text + event.text } : now,
            );
          } else if (event.type === "done") {
            add([event.answer.message, event.answer.answer]);
            answered = true;
          } else if (event.type === "error") {
            failure = event.message;
          }
        },
      );
    } catch (error) {
      if (abort.signal.aborted) {
        // Stopped: stopAnswer shows the outcome.
      } else if (error instanceof ApiError && error.status === 401) {
        router.replace("/login");
      } else {
        failure =
          error instanceof StreamBrokenError || error instanceof NetworkError
            ? new StreamBrokenError().message
            : errorMessage(error);
        if (error instanceof ApiError) react(error);
      }
    } finally {
      controller.current = null;
    }
    if (abort.signal.aborted) return;
    setPending(null);
    busy.current = false;
    answering.current = null;
    void loadApprovals();
    if (answered) {
      setAnswers((count) => count + 1);
      setOutcome({ text: "Answer complete.", alert: false });
    } else {
      await refreshLatest();
      setOutcome({ text: failure ?? "The answer could not go on.", alert: true });
    }
  }

  async function discard() {
    if (busy.current || !window.confirm("Discard this answer? Nothing more of it will run.")) return;
    try {
      await apiFetch(`${path}/approvals/discard`, { method: "POST" });
      setWaitingText("");
      setOutcome({ text: "The answer was discarded.", alert: false });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setOutcome({ text: errorMessage(error), alert: true });
    } finally {
      void loadApprovals();
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const content = draft;
    if (!canSend || busy.current || content.trim() === "") return;
    setDraft("");
    void send(crypto.randomUUID(), content, false);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter sends; Shift+Enter starts a new line, as in most chats.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  /** Retry stays unavailable until the server has stopped: it would stop the retry too. */
  async function stopAnswer() {
    if (!pending || pending.phase === "stopping") return;
    const { requestId, content } = pending;
    setPending({ ...pending, phase: "stopping" });
    controller.current?.abort();
    await stopOnServer(requestId);
    await showWhatWasKept(requestId, content, { text: STOPPED, alert: false });
  }

  /** Only a message the server has: one it does not have went back to the box. */
  function retry() {
    if (repeatable?.request_id) void send(repeatable.request_id, repeatable.content, true);
  }

  async function loadEarlier() {
    if (history.kind !== "ready" || history.nextBefore === null) return;
    setMoreError(null);
    try {
      const { data } = await apiFetch<MessagePage>(
        `${path}/messages?before=${history.nextBefore}`,
        { cache: "no-store" },
      );
      setHistory((now) =>
        now.kind === "ready"
          ? { ...now, messages: merge(now.messages, data.items), nextBefore: data.next_before }
          : now,
      );
    } catch (error) {
      setMoreError(errorMessage(error));
    }
  }

  function startRemembering(message: ChatMessage) {
    if (!memory) return;
    setRememberError(null);
    // By characters, as the server counts them, so that no emoji is cut in half.
    const text = Array.from(message.content).slice(0, memory.max_chars).join("");
    setRemembering({ sequence: message.sequence, text });
  }

  async function saveNote(event: FormEvent) {
    event.preventDefault();
    if (!remembering || saving) return;
    setSaving(true);
    setRememberError(null);
    try {
      await apiSend("POST", `${path}/remember`, remembering);
      setRemembering(null);
      setOutcome({ text: "Saved to your memory for this agent.", alert: false });
      setMemoryReads((count) => count + 1);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setRememberError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (running || !window.confirm("Delete this conversation permanently?")) return;
    try {
      await apiFetch(fromHere > 0 && deleteNotes ? `${path}?delete_notes=true` : path, {
        method: "DELETE",
      });
      document.getElementById("content")?.focus();
      router.replace(chatsPath(workspaceId, agentId));
    } catch (error) {
      setOutcome({ text: errorMessage(error), alert: false });
    }
  }

  const fromHere =
    memory?.notes.filter((note) => note.from_conversation === conversationId).length ?? 0;
  const withNotes = memory !== null && memory.enabled && memory.notes.length > 0;
  const subject = hasDocuments
    ? withNotes
      ? "chatKnowledgeMemory"
      : "chatKnowledge"
    : withNotes
      ? "chatMemory"
      : "chat";

  return (
    <div className="mx-auto flex w-full max-w-[42.5rem] flex-col gap-8">
      <Link
        href={chatsPath(workspaceId, agentId)}
        className="self-start text-sm text-muted underline hover:text-fg"
      >
        All conversations with {agent.name}
      </Link>
      <PageHeading title={`Chat with ${agent.name}`} className={`-mt-4 ${textClass}`}>
        Chat with {agent.name}
      </PageHeading>
      {agent.status !== "active" && (
        <p role="note" className="rounded-md bg-subtle px-3 py-2 text-sm">
          This agent is {agent.status}. It cannot answer until it is{" "}
          {agent.status === "paused" ? "resumed" : "restored and resumed"}.
        </p>
      )}
      {builder === "unavailable" && (
        <p role="note">Chat is not available: no AI provider is set up on this server.</p>
      )}
      {builder === "unknown" && (
        <p role="note">
          Chat is not available right now.{" "}
          <button type="button" onClick={() => void loadBuilder()} className="underline">
            Check again
          </button>
        </p>
      )}
      {history.nextBefore !== null && (
        <button type="button" onClick={() => void loadEarlier()} className={buttonClass}>
          Show earlier messages
        </button>
      )}
      {moreError && <p role="alert">{moreError}</p>}
      {messages.length === 0 && !pending ? (
        <p>No messages yet. Write the first one below.</p>
      ) : (
        <ol aria-label="Conversation" className="flex flex-col gap-7">
          {messages.map((message) => (
            <Fragment key={message.id}>
              <MessageItem
                message={message}
                decided={approvals.filter(
                  (approval) =>
                    approval.answer_sequence === message.sequence && approval.status !== "pending",
                )}
                agentName={agent.name}
                onRemember={
                  message.role === "user" && memory?.enabled && remembering === null
                    ? () => startRemembering(message)
                    : undefined
                }
              />
              {remembering?.sequence === message.sequence && memory && (
                <li>
                  <form onSubmit={saveNote} className="flex flex-col gap-2">
                    <label htmlFor="remember-text">Note to save to your memory</label>
                    <textarea
                      id="remember-text"
                      value={remembering.text}
                      maxLength={memory.max_chars}
                      rows={3}
                      aria-describedby="remember-help"
                      onChange={(event) =>
                        setRemembering({ sequence: message.sequence, text: event.target.value })
                      }
                    />
                    <p id="remember-help" className="text-sm text-muted">
                      {remembering.text.length} of {memory.max_chars} characters. Only you can see
                      your notes, and the agent keeps them in mind in every conversation.
                    </p>
                    {rememberError && <p role="alert">{rememberError}</p>}
                    <div className="flex gap-2">
                      <button type="submit" aria-disabled={saving} className={primaryButtonClass}>
                        Save note
                      </button>
                      <button
                        type="button"
                        onClick={() => setRemembering(null)}
                        className={buttonClass}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                </li>
              )}
              {!pending &&
                waiting.some((approval) => approval.message_sequence === message.sequence) && (
                  <li className="flex flex-col gap-3">
                    {waitingText && (
                      <div className="flex flex-col gap-1">
                        <span className="text-sm font-medium">{agent.name} (waiting)</span>
                        <p className={textClass}>{waitingText}</p>
                      </div>
                    )}
                    {waiting
                      .filter((approval) => approval.message_sequence === message.sequence)
                      .map((approval) => (
                      <section
                        key={approval.id}
                        aria-labelledby={`approval-${approval.id}`}
                        className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4"
                      >
                        <h2 id={`approval-${approval.id}`} className="font-semibold">
                          {agent.name} asks to use {toolLabel(approval.tool_name)}
                        </h2>
                        {approval.summary !== null && (
                          <p className={textClass}>{approval.summary}</p>
                        )}
                        {approval.status === "pending" ? (
                          <>
                            <p className="text-sm text-muted">
                              Nothing happens unless you approve. This request expires at{" "}
                              {formatTime(approval.expires_at)}.
                            </p>
                            <div className="flex flex-wrap gap-2">
                              <button
                                type="button"
                                aria-disabled={deciding !== null}
                                onClick={() => void decide(approval, true)}
                                className={primaryButtonClass}
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                aria-disabled={deciding !== null}
                                onClick={() => void decide(approval, false)}
                                className={buttonClass}
                              >
                                Deny
                              </button>
                            </div>
                          </>
                        ) : (
                          <p>{DECIDED[approval.status]}.</p>
                        )}
                      </section>
                    ))}
                    <div className="flex flex-wrap gap-2">
                      {!undecided && (
                        <button
                          type="button"
                          onClick={() => void continueAnswer()}
                          className={buttonClass}
                        >
                          Continue the answer
                        </button>
                      )}
                      <button type="button" onClick={() => void discard()} className={buttonClass}>
                        Discard this answer
                      </button>
                    </div>
                  </li>
                )}
            </Fragment>
          ))}
          {pending && !pending.stored && (
            <li className="flex flex-col gap-1.5 rounded-xl bg-subtle px-4 py-3">
              <span className="text-sm font-medium">You</span>
              <p className={textClass}>{pending.content}</p>
            </li>
          )}
          {pending && pending.phase !== "sending" && (
            <li className="flex flex-col gap-1.5" aria-busy="true">
              <span className="flex items-center gap-2 text-sm font-medium">
                <span aria-hidden="true" className="size-2 rounded-full bg-accent" />
                {agent.name}
              </span>
              {pending.text && <p className={textClass}>{pending.text}</p>}
              {!pending.text && <p>…</p>}
            </li>
          )}
        </ol>
      )}
      <p role="status" aria-live="polite">
        {pending ? STATUS[pending.phase] : outcome && !outcome.alert ? outcome.text : ""}
      </p>
      {!pending && outcome?.alert && <p role="alert">{outcome.text}</p>}
      <div className="flex flex-wrap gap-2">
        {running && (
          <button
            type="button"
            onClick={() => void stopAnswer()}
            aria-disabled={pending.phase === "stopping"}
            className={buttonClass}
          >
            Stop answering
          </button>
        )}
        {repeatable && canSend && (
          <button type="button" onClick={retry} className={buttonClass}>
            Retry the last message
          </button>
        )}
      </div>
      <form onSubmit={submit} className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4">
        <p role="note" id="chat-notice" aria-live="polite" className="text-sm text-muted">
          {disclosure !== null ? noticeText(disclosure, subject) : ""}
        </p>
        <label htmlFor="chat-message" className="text-sm font-medium">
          Message
        </label>
        <textarea
          id="chat-message"
          ref={composer}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          maxLength={MAX_CHARACTERS}
          rows={4}
          disabled={!canSend}
          aria-describedby="chat-notice chat-help"
          className="w-full resize-y rounded-md border px-3 py-2"
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p id="chat-help" className="text-xs text-muted">
            {waiting.length > 0
              ? "Approve or deny the agent's request above, or continue the answer, before writing again."
              : `Enter sends, Shift+Enter starts a new line. At most ${MAX_CHARACTERS.toLocaleString()} characters.`}
          </p>
          <button
            type="submit"
            disabled={!canSend}
            aria-disabled={running || draft.trim() === ""}
            className={primaryButtonClass}
          >
            Send
          </button>
        </div>
      </form>
      <section aria-labelledby="delete-heading" className="flex flex-col gap-3 border-t border-line pt-6">
        <h2 id="delete-heading" className="text-sm font-medium text-muted">
          Delete conversation
        </h2>
        {fromHere > 0 && (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={deleteNotes}
              onChange={(event) => setDeleteNotes(event.target.checked)}
            />
            Also delete the {fromHere} {fromHere === 1 ? "note" : "notes"} saved from this
            conversation
          </label>
        )}
        <button
          type="button"
          aria-disabled={running}
          onClick={() => void remove()}
          className={dangerButtonClass}
        >
          Delete permanently
        </button>
      </section>
    </div>
  );
}

type MessageProps = {
  message: ChatMessage;
  agentName: string;
  onRemember?: () => void;
  /** Requests this answer made and their outcome. */
  decided?: Approval[];
};

function MessageItem({ message, agentName, onRemember, decided = [] }: MessageProps) {
  const mine = message.role === "user";
  return (
    <li className={`flex flex-col gap-1.5 ${mine ? "rounded-xl bg-subtle px-4 py-3" : ""}`}>
      <span className="flex flex-wrap items-center gap-x-2 text-sm font-medium">
        {!mine && <span aria-hidden="true" className="size-2 rounded-full bg-accent" />}
        {mine ? "You" : agentName}{" "}
        <span className="text-xs font-normal text-muted">
          {formatTime(message.created_at)}
          {!mine && message.agent_version !== null && ` · version ${message.agent_version}`}
        </span>
      </span>
      <p className={textClass}>{message.content}</p>
      {!mine && message.sources.length > 0 && (
        <p className={`text-xs text-muted ${textClass}`}>
          Sources: {sourceLabels(message.sources).join("; ")}
        </p>
      )}
      {!mine && (message.tools_used?.length ?? 0) > 0 && (
        <p className="text-xs text-muted">Used {message.tools_used!.map(toolLabel).join(", ")}</p>
      )}
      {decided.map((approval) => (
        <p key={approval.id} className="text-xs text-muted">
          {DECIDED[approval.status]}: {toolLabel(approval.tool_name)}
        </p>
      ))}
      {onRemember && (
        <button type="button" onClick={onRemember} className={`${linkButtonClass} text-xs`}>
          Remember this
        </button>
      )}
    </li>
  );
}

/** Each document and page once, first cited first; every deleted document as one. */
function sourceLabels(sources: Source[]): string[] {
  const labels: string[] = [];
  for (const { name, page } of sources) {
    const label =
      name === null ? "deleted document" : page === null ? name : `${name}, page ${page}`;
    if (!labels.includes(label)) labels.push(label);
  }
  return labels;
}

function ConversationMissing({ workspaceId, agentId }: { workspaceId: string; agentId: string }) {
  return (
    <div className="flex flex-col gap-4">
      <PageHeading>Conversation not found</PageHeading>
      <p>It does not exist, was deleted, or is not yours.</p>
      <Link href={chatsPath(workspaceId, agentId)} className="self-start text-sm text-muted underline hover:text-fg">
        Your conversations with this agent
      </Link>
    </div>
  );
}
