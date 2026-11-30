"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { buttonClass, primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import { agentPath, agentsPath } from "./paths";
import { type AgentPage, type AgentSummary, STATUS_LABEL } from "./types";
import { Loading } from "@/components/Skeleton";

type State =
  | { kind: "loading" }
  | { kind: "ready"; agents: AgentSummary[]; total: number; offset: number }
  | { kind: "missing" }
  | { kind: "error"; message: string };

const PAGE_SIZE = 100;

export function AgentList({ workspaceId, archived }: { workspaceId: string; archived: boolean }) {
  const router = usePageRouter();
  const path = agentsPath(workspaceId);
  const [state, setState] = useState<State>({ kind: "loading" });
  const [moreError, setMoreError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);

  const fetchPage = useCallback(
    async (offset: number) => {
      const query = `archived=${archived}&limit=${PAGE_SIZE}&offset=${offset}`;
      return (await apiFetch<AgentPage>(`${path}?${query}`, { cache: "no-store" })).data;
    },
    [path, archived],
  );

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const { items, total } = await fetchPage(0);
      setState({ kind: "ready", agents: items, total, offset: items.length });
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) router.replace("/login");
      else if (status === 404 || status === 422) setState({ kind: "missing" });
      else setState({ kind: "error", message: errorMessage(error) });
    }
  }, [fetchPage, router]);

  useEffect(() => {
    void load();
  }, [load]);

  if (state.kind === "loading") return <Loading label="Loading agents…" />;
  if (state.kind === "missing") return <WorkspaceMissing />;
  if (state.kind === "error") {
    return <ErrorRetry message={state.message} onRetry={() => void load()} />;
  }
  const { agents, total, offset } = state;

  async function showMore() {
    if (inFlight.current) return;
    inFlight.current = true;
    setPending(true);
    setMoreError(null);
    try {
      const page = await fetchPage(offset);
      // Agents created meanwhile push others onto the next page, so some may come twice.
      const known = new Set(agents.map(({ id }) => id));
      const next = offset + page.items.length;
      // This button is about to go away: keep focus on the page, not lost.
      if (next >= page.total || page.items.length === 0) {
        document.getElementById("content")?.focus();
      }
      setState({
        kind: "ready",
        agents: [...agents, ...page.items.filter(({ id }) => !known.has(id))],
        total: page.items.length === 0 ? next : page.total,
        offset: next,
      });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setMoreError(errorMessage(error));
    }
    inFlight.current = false;
    setPending(false);
  }

  const views = [
    { label: "Current", href: path, isCurrent: !archived },
    { label: "Archived", href: `${path}?view=archived`, isCurrent: archived },
  ];
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <PageHeading title={archived ? "Archived agents" : "My Agents"}>
          {archived ? "Archived agents" : "My Agents"}
        </PageHeading>
        <Link href={`${path}/new`} className={primaryButtonClass}>
          New agent
        </Link>
      </div>
      <nav aria-label="Agent views">
        <ul className="flex gap-5 border-b border-line text-sm">
          {views.map(({ label, href, isCurrent }) => (
            <li key={label}>
              <Link
                href={href}
                aria-current={isCurrent ? "page" : undefined}
                onClick={(event) => {
                  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                  // The list is replaced: without this, focus would be lost with the link.
                  document.getElementById("content")?.focus();
                }}
                className={`-mb-px block border-b-2 pb-2 ${
                  isCurrent
                    ? "border-accent font-medium text-fg"
                    : "border-transparent text-muted hover:text-fg"
                }`}
              >
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {agents.length === 0 ? (
        <div className="rounded-xl border border-dashed border-line-strong px-5 py-10 text-center">
          <p className="font-medium">{archived ? "No archived agents." : "No agents yet."}</p>
          {!archived && (
            <p className="mt-1 text-sm text-muted">
              No current agents in this workspace. Use New agent to create one.
            </p>
          )}
        </div>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {agents.map((agent) => (
            <li key={agent.id} className="flex flex-col gap-1 px-5 py-4 break-words">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <Link
                  href={agentPath(workspaceId, agent.id)}
                  className="min-w-0 font-medium whitespace-pre-wrap [overflow-wrap:anywhere] hover:underline"
                >
                  {agent.name}
                </Link>
                <p className="text-xs text-muted">Status: {STATUS_LABEL[agent.status]}</p>
              </div>
              {agent.purpose && <p className="text-sm whitespace-pre-wrap text-muted">{agent.purpose}</p>}
            </li>
          ))}
        </ul>
      )}
      {moreError && <p role="alert">{moreError}</p>}
      {offset < total && (
        <button
          type="button"
          aria-disabled={pending}
          onClick={() => void showMore()}
          className={buttonClass}
        >
          {pending ? "Loading…" : "Show more"}
        </button>
      )}
    </div>
  );
}
