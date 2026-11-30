"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { buttonClass, dangerButtonClass, primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { AgentMissing } from "@/features/agents/AgentMissing";
import { noticeText } from "@/features/agents/disclosure";
import { agentPath, sourcesPath } from "@/features/agents/paths";
import { useAgent } from "@/features/agents/useAgent";
import { useBuilder } from "@/features/agents/useBuilder";
import { formatTime } from "@/features/chat/time";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import { type KnowledgeSource, SOURCES_PAGE, type SourcePage, STATUS_LABEL } from "./types";
import { Loading } from "@/components/Skeleton";

const POLL_MS = 3_000;
const textClass = "break-words whitespace-pre-wrap";

type List =
  | { kind: "loading" }
  | { kind: "ready"; items: KnowledgeSource[] }
  | { kind: "error"; message: string };

const busy = (source: KnowledgeSource) =>
  source.status === "pending" || source.status === "processing";

function size(bytes: number): string {
  if (bytes < 1_000_000) return `${Math.max(1, Math.round(bytes / 1_000))} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/** What changed since the last look, in words: announced once, politely. */
function changes(before: KnowledgeSource[], after: KnowledgeSource[]): string {
  const was = new Map(before.map((source) => [source.id, source.status]));
  return after
    .filter((source) => was.has(source.id) && was.get(source.id) !== source.status)
    .map((source) =>
      source.status === "ready"
        ? `${source.name} is ready.`
        : source.status === "failed"
          ? `${source.name} could not be processed.`
          : "",
    )
    .filter(Boolean)
    .join(" ");
}

type Props = { workspaceId: string; agentId: string };

/** The agent's documents: add, watch them being processed, delete. Names are shown as text. */
export function KnowledgeView({ workspaceId, agentId }: Props) {
  const router = usePageRouter();
  const { state: agentState, load: loadAgent } = useAgent(workspaceId, agentId);
  const { disclosure } = useBuilder(workspaceId);
  const path = sourcesPath(workspaceId, agentId);
  const [list, setList] = useState<List>({ kind: "loading" });
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const inFlight = useRef(false);
  const input = useRef<HTMLInputElement>(null);
  const shown = useRef<KnowledgeSource[]>([]);
  // Only the newest request may change the list: an older one may answer last.
  const requests = useRef(0);
  // Bumped when a check fails, so that the next one is still made.
  const [failedChecks, setFailedChecks] = useState(0);

  const read = useCallback(async () => {
    const request = ++requests.current;
    const { data } = await apiFetch<SourcePage>(`${path}?limit=${SOURCES_PAGE}`, {
      cache: "no-store",
    });
    if (request !== requests.current) return;
    const changed = changes(shown.current, data.items);
    if (changed) setStatus(changed);
    shown.current = data.items;
    setList({ kind: "ready", items: data.items });
  }, [path]);

  const load = useCallback(async () => {
    setList({ kind: "loading" });
    try {
      await read();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setList({ kind: "error", message: errorMessage(error) });
    }
  }, [read, router]);

  useEffect(() => {
    void load();
  }, [load]);

  const processing = list.kind === "ready" && list.items.some(busy);
  useEffect(() => {
    if (!processing) return;
    const timer = setTimeout(() => {
      read().catch(() => setFailedChecks((count) => count + 1));
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [processing, list, read, failedChecks]);

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current || disclosure === null) return;
    setUploadError(null);
    if (!file) {
      setUploadError("Choose a file first.");
      return;
    }
    inFlight.current = true;
    setUploading(true);
    try {
      const { data } = await apiFetch<KnowledgeSource>(path, {
        method: "POST",
        headers: {
          "Content-Type": file.type || "application/octet-stream",
          // A header holds only plain characters, and the server reads the name back from this.
          "X-File-Name": encodeURIComponent(file.name),
        },
        body: file,
      });
      setStatus(`${data.name} was added. It is being processed.`);
      setFile(null);
      if (input.current) input.current.value = "";
      await read().catch(() => undefined);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setUploadError(errorMessage(error));
    } finally {
      inFlight.current = false;
      setUploading(false);
    }
  }

  async function remove(source: KnowledgeSource) {
    setDeleteError(null);
    const question = `Delete ${source.name}? The agent stops using it, and answers that cited it show it as deleted.`;
    if (!window.confirm(question)) return;
    try {
      await apiFetch(`${path}/${encodeURIComponent(source.id)}`, { method: "DELETE" });
      setStatus(`${source.name} was deleted.`);
      await read().catch(() => undefined);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setDeleteError(`${source.name} was not deleted. ${errorMessage(error)}`);
    }
  }

  if (agentState.kind === "loading") return <Loading label="Loading…" />;
  if (agentState.kind === "workspace missing") return <WorkspaceMissing />;
  if (agentState.kind === "missing") return <AgentMissing workspaceId={workspaceId} />;
  if (agentState.kind === "error") {
    return <ErrorRetry message={agentState.message} onRetry={loadAgent} />;
  }
  const { agent } = agentState;
  const notice = disclosure !== null ? noticeText(disclosure, "knowledge") : "";

  return (
    <div className="flex flex-col gap-6">
      <Link href={agentPath(workspaceId, agentId)} className="self-start text-sm text-muted underline hover:text-fg">
        Back to {agent.name}
      </Link>
      <PageHeading title={`Knowledge of ${agent.name}`} className={textClass}>
        Knowledge of {agent.name}
      </PageHeading>
      <p>
        Documents this agent uses to answer, with their sources shown under each answer. Anyone in
        the workspace can add or delete them. PDF, DOCX, TXT and Markdown, up to 10 MB each.
      </p>
      <form onSubmit={upload} className="flex flex-col gap-2" aria-labelledby="add-heading">
        <h2 id="add-heading" className="text-lg font-semibold">
          Add a document
        </h2>
        {notice && (
          <p role="note" id="knowledge-notice" className="rounded-md border border-line bg-subtle px-3 py-2 text-sm">
            {notice}
          </p>
        )}
        <label htmlFor="knowledge-file">Document to add</label>
        <input
          id="knowledge-file"
          ref={input}
          type="file"
          accept=".pdf,.docx,.txt,.md"
          disabled={uploading || disclosure === null}
          aria-describedby={notice ? "knowledge-notice" : undefined}
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <button type="submit" aria-disabled={uploading || disclosure === null} className={primaryButtonClass}>
          {uploading ? "Uploading…" : "Upload"}
        </button>
        {uploadError && <p role="alert">{uploadError}</p>}
      </form>
      <p role="status" aria-live="polite">
        {status}
      </p>
      <section aria-labelledby="documents-heading" className="flex flex-col gap-4">
        <h2 id="documents-heading" className="text-lg font-semibold">
          Documents
        </h2>
        {deleteError && <p role="alert">{deleteError}</p>}
        {list.kind === "loading" && <p>Loading documents…</p>}
        {list.kind === "error" && (
          <div className="flex flex-col gap-2">
            <p>{list.message}</p>
            <button type="button" onClick={() => void load()} className={buttonClass}>
              Try again
            </button>
          </div>
        )}
        {list.kind === "ready" && list.items.length === 0 && (
          <p>No documents yet. Add the first one above.</p>
        )}
        {list.kind === "ready" && list.items.length > 0 && (
          <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
            {list.items.map((source) => (
              <li key={source.id} className="flex flex-col gap-1.5 px-5 py-4">
                <span className={`font-medium ${textClass}`}>{source.name}</span>
                <span className="text-sm text-muted">
                  {source.kind.toUpperCase()} · {size(source.size_bytes)} · added{" "}
                  {formatTime(source.created_at)}
                </span>
                <span className="text-sm">
                  {source.status === "failed" && source.error_message
                    ? `${STATUS_LABEL.failed}: ${source.error_message}`
                    : STATUS_LABEL[source.status]}
                </span>
                <button
                  type="button"
                  onClick={() => void remove(source)}
                  aria-label={`Delete ${source.name}`}
                  className={`${dangerButtonClass} mt-1 px-2.5 py-1 text-xs`}
                >
                  Delete
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
