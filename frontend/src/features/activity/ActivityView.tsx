"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { buttonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { chatsPath } from "@/features/agents/paths";
import { formatTime } from "@/features/chat/time";
import { formatCost, formatCount, formatMonth } from "@/features/usage/format";
import type { Workspace } from "@/features/workspaces/types";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import type { Counts, Run, RunPage, Status } from "./types";
import {
  figureClass,
  figureLabelClass,
  figuresClass,
  figureValueClass,
} from "@/components/surfaces";

export const STATUS_LABELS: Record<Status, string> = {
  running: "Running",
  succeeded: "Answered",
  failed: "Failed",
  cancelled: "Stopped",
  timed_out: "Timed out",
  waiting_approval: "Waiting for approval",
};


type State =
  | { kind: "loading" }
  | { kind: "ready"; role: Workspace["role"]; runs: Run[]; next: string | null; counts: Counts | null }
  | { kind: "missing" }
  | { kind: "error"; message: string };

function duration(ms: number | null): string {
  if (ms === null) return "not finished";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function RunItem({ workspaceId, run }: { workspaceId: string; run: Run }) {
  return (
    <li className="flex flex-col gap-2 px-5 py-4">
      <p className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="min-w-0 font-medium [overflow-wrap:anywhere]">{run.agent_name}</span>
        <span className="text-sm text-muted">{STATUS_LABELS[run.status]}</span>
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-sm [&_dt]:text-muted">
        <dt>Started</dt>
        <dd>{formatTime(run.started_at)}</dd>
        <dt>Duration</dt>
        <dd>{duration(run.duration_ms)}</dd>
        <dt>Tools used</dt>
        <dd>{run.tools_used.length ? run.tools_used.join(", ") : "none"}</dd>
        <dt>Model calls</dt>
        <dd>{formatCount(run.model_calls)}</dd>
        <dt>Estimated cost</dt>
        <dd>{run.cost_nano_usd === null ? "unknown" : formatCost(run.cost_nano_usd)}</dd>
        {run.error_code && (
          <>
            <dt>Reason</dt>
            <dd className="break-words">{run.error_code.replaceAll("_", " ")}</dd>
          </>
        )}
      </dl>
      <Link
        href={chatsPath(workspaceId, run.agent_id)}
        className="w-fit underline"
      >
        Your conversations<span className="sr-only"> with {run.agent_name}</span>
      </Link>
    </li>
  );
}

/** The caller's own runs, newest first; owners also see the workspace's counts. No text. */
export function ActivityView({ id }: { id: string }) {
  const router = usePageRouter();
  const base = `/workspaces/${encodeURIComponent(id)}`;
  const [state, setState] = useState<State>({ kind: "loading" });
  const [more, setMore] = useState<"idle" | "loading" | string>("idle");
  const [announce, setAnnounce] = useState("");
  const latest = useRef(0);

  const failed = useCallback(
    (caught: unknown) => {
      const status = caught instanceof ApiError ? caught.status : 0;
      if (status === 401) router.replace("/login");
      else if (status === 404 || status === 422) setState({ kind: "missing" });
      else setState({ kind: "error", message: errorMessage(caught) });
    },
    [router],
  );

  const load = useCallback(async () => {
    const request = ++latest.current;
    setState({ kind: "loading" });
    try {
      const [workspace, page] = await Promise.all([
        apiFetch<Workspace>(base, { cache: "no-store" }),
        apiFetch<RunPage>(`${base}/activity`, { cache: "no-store" }),
      ]);
      // The counts are extra: if they fail, the person still sees their own runs.
      let counts: Counts | null = null;
      if (workspace.data.role === "owner") {
        try {
          counts = (await apiFetch<Counts>(`${base}/activity/summary`, { cache: "no-store" }))
            .data;
        } catch (caught) {
          if (caught instanceof ApiError && caught.status === 401) throw caught;
        }
      }
      if (request !== latest.current) return;
      setState({
        kind: "ready",
        role: workspace.data.role,
        runs: page.data.items,
        next: page.data.next_before,
        counts,
      });
    } catch (caught) {
      if (request === latest.current) failed(caught);
    }
  }, [base, failed]);

  useEffect(() => {
    void load();
  }, [load]);

  async function older() {
    if (state.kind !== "ready" || !state.next || more === "loading") return;
    const request = latest.current;
    setMore("loading");
    setAnnounce("");
    try {
      const { data } = await apiFetch<RunPage>(
        `${base}/activity?before=${encodeURIComponent(state.next)}`,
        { cache: "no-store" },
      );
      if (request !== latest.current) return;
      setState((current) =>
        current.kind === "ready"
          ? { ...current, runs: [...current.runs, ...data.items], next: data.next_before }
          : current,
      );
      setMore("idle");
      const count = data.items.length;
      setAnnounce(`${count} older ${count === 1 ? "run" : "runs"} shown.`);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) router.replace("/login");
      // The page it continued from is gone (its conversation was deleted): start again.
      else if (caught instanceof ApiError && caught.status === 422) {
        setMore("idle");
        setAnnounce("The list changed, so it starts again from your newest runs.");
        void load();
      } else setMore(errorMessage(caught));
    }
  }

  if (state.kind === "missing") return <WorkspaceMissing />;
  return (
    <div className="flex flex-col gap-6">
      <PageHeading title="Activity">Activity</PageHeading>
      <p>
        Your own agent runs in this workspace, newest first. Nobody else sees them, owners
        included, and nothing anyone wrote is shown here.
      </p>
      <p role="status">{state.kind === "loading" ? "Loading activity…" : announce}</p>
      {state.kind === "error" && <ErrorRetry message={state.message} onRetry={() => void load()} />}
      {state.kind === "ready" && state.counts && (
        <section aria-labelledby="workspace-counts" className="flex flex-col gap-3">
          <h2 id="workspace-counts" className="text-lg font-semibold">
            The workspace in {formatMonth(state.counts.month)}
          </h2>
          <p className="text-sm text-muted">
            Counts only, for owners: nobody&apos;s runs or conversations.
          </p>
          <dl className={`${figuresClass} sm:grid-cols-2 lg:grid-cols-4`}>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Runs</dt>
              <dd className={figureValueClass}>{formatCount(state.counts.runs)}</dd>
            </div>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Answered</dt>
              <dd className={figureValueClass}>
                {formatCount(state.counts.by_status.succeeded)}
              </dd>
            </div>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Failed, stopped or timed out</dt>
              <dd className={figureValueClass}>
                {formatCount(
                  state.counts.by_status.failed +
                    state.counts.by_status.cancelled +
                    state.counts.by_status.timed_out,
                )}
              </dd>
            </div>
            <div className={figureClass}>
              <dt className={figureLabelClass}>People / agents</dt>
              <dd className={figureValueClass}>
                {formatCount(state.counts.people)} / {formatCount(state.counts.agents)}
              </dd>
            </div>
          </dl>
        </section>
      )}
      {state.kind === "ready" && (
        <section aria-labelledby="own-runs" className="flex flex-col gap-3">
          <h2 id="own-runs" className="text-lg font-semibold">
            Your runs
          </h2>
          {state.runs.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line-strong px-5 py-8 text-center text-muted">
              You have not run an agent in this workspace yet.
            </p>
          ) : (
            <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
              {state.runs.map((run) => (
                <RunItem key={run.id} workspaceId={id} run={run} />
              ))}
            </ul>
          )}
          {state.next && (
            <button
              type="button"
              className={buttonClass}
              onClick={() => void older()}
              disabled={more === "loading"}
            >
              {more === "loading" ? "Loading…" : "Show older runs"}
            </button>
          )}
          {more !== "idle" && more !== "loading" && <p role="alert">{more}</p>}
        </section>
      )}
    </div>
  );
}
