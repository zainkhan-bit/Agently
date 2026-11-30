"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { Loading } from "@/components/Skeleton";
import { listClass, metaClass, rowClass, sectionHeadingClass } from "@/components/surfaces";
import { STATUS_LABELS } from "@/features/activity/ActivityView";
import type { Run, RunPage } from "@/features/activity/types";
import { AgentCount } from "@/features/agents/AgentCount";
import { formatTime } from "@/features/chat/time";
import { formatCost, formatCount } from "@/features/usage/format";
import type { Usage } from "@/features/usage/types";
import { apiFetch } from "@/lib/api";

import { useWorkspace } from "./useWorkspace";
import { WorkspaceMissing } from "./WorkspaceMissing";

const RECENT = 5;

/** Loads one part of the overview; a failure shows a dash there, never an error page. */
function useOptional<T>(url: string): T | null | "failed" {
  const [value, setValue] = useState<T | null | "failed">(null);
  useEffect(() => {
    let live = true;
    apiFetch<T>(url, { cache: "no-store" }).then(
      ({ data }) => live && setValue(data),
      () => live && setValue("failed"),
    );
    return () => {
      live = false;
    };
  }, [url]);
  return value;
}

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 bg-surface px-4 py-4 sm:px-5">
      <dt className="text-sm text-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Value({ value }: { value: string | null | "failed" }) {
  if (value === null) {
    return (
      <span className="block">
        <span className="sr-only">Loading…</span>
        <span aria-hidden="true" className="skeleton mt-1 block h-7 w-16" />
      </span>
    );
  }
  if (value === "failed") {
    return (
      <span className="text-xl font-semibold text-muted sm:text-2xl">
        <span aria-hidden="true">–</span>
        <span className="sr-only">Not available</span>
      </span>
    );
  }
  return (
    <span className="text-xl font-semibold tabular-nums [overflow-wrap:anywhere] sm:text-2xl">
      {value}
    </span>
  );
}

export function DashboardView({ id }: { id: string }) {
  const { state, load } = useWorkspace(id);
  const base = `/workspaces/${encodeURIComponent(id)}`;
  const usage = useOptional<Usage>(`${base}/usage`);
  const runs = useOptional<RunPage>(`${base}/activity`);

  if (state.kind === "loading") return <Loading label="Loading dashboard…" />;
  if (state.kind === "missing") return <WorkspaceMissing />;
  if (state.kind === "error") {
    return <ErrorRetry message={state.message} onRetry={() => void load()} />;
  }
  const { workspace, members } = state;
  const ready = typeof usage === "object" && usage !== null ? usage : null;
  const recent: Run[] | null | "failed" =
    typeof runs === "object" && runs !== null ? runs.items.slice(0, RECENT) : runs;

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex min-w-0 flex-col gap-1">
          <PageHeading
            title={`Dashboard: ${workspace.name}`}
            className="break-words whitespace-pre-wrap"
          >
            {workspace.name}
          </PageHeading>
          <p className={metaClass}>Overview of this workspace.</p>
        </div>
        <Link href={`${base}/agents/new`} className={primaryButtonClass}>
          New agent
        </Link>
      </div>

      <dl className="grid gap-px overflow-hidden rounded-xl border border-line bg-line grid-cols-2 lg:grid-cols-4">
        <Figure label="Agents">
          <AgentCount workspaceId={id} />
        </Figure>
        <Figure label="Members">
          <span className="text-xl font-semibold tabular-nums sm:text-2xl">{members.length}</span>
          <span className="block text-xs text-muted">
            Your role: <span className="capitalize">{workspace.role}</span>
          </span>
        </Figure>
        <Figure label="Model calls">
          <Value value={ready ? formatCount(ready.totals.calls) : (usage as null | "failed")} />
          <span className="block text-xs text-muted">
            this month{ready?.scope === "own" ? ", yours only" : ""}
          </span>
        </Figure>
        <Figure label="Estimated cost">
          <Value value={ready ? formatCost(ready.totals.cost_nano_usd) : (usage as null | "failed")} />
          <span className="block text-xs text-muted">
            this month{ready?.scope === "own" ? ", yours only" : ""}
          </span>
        </Figure>
      </dl>

      <section aria-labelledby="recent-heading" className="flex flex-col gap-3">
        <div className="flex items-baseline justify-between gap-4">
          <h2 id="recent-heading" className={sectionHeadingClass}>
            Your recent answers
          </h2>
          <Link href={`${base}/activity`} className="text-sm text-muted underline hover:text-fg">
            All activity
          </Link>
        </div>
        {recent === null && <div aria-hidden="true" className="skeleton h-24 rounded-xl" />}
        {recent === "failed" && (
          <p className={metaClass}>Recent answers could not be loaded. The Activity page has them.</p>
        )}
        {Array.isArray(recent) && recent.length === 0 && (
          <div className="rounded-xl border border-dashed border-line-strong px-5 py-8 text-center">
            <p className="font-medium">No conversations yet.</p>
            <p className={`${metaClass} mt-1`}>
              Open one of <Link href={`${base}/agents`} className="underline">your agents</Link> and
              ask it something.
            </p>
          </div>
        )}
        {Array.isArray(recent) && recent.length > 0 && (
          <ul className={listClass}>
            {recent.map((run) => (
              <li key={run.id} className={`${rowClass} flex flex-wrap items-baseline gap-x-3 gap-y-1`}>
                <Link
                  href={`${base}/agents/${encodeURIComponent(run.agent_id)}/conversations`}
                  className="min-w-0 font-medium [overflow-wrap:anywhere] hover:underline"
                >
                  {run.agent_name}
                </Link>
                <span className="text-sm text-muted">{STATUS_LABELS[run.status]}</span>
                <span className="ml-auto text-sm text-muted tabular-nums">
                  {formatTime(run.started_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
