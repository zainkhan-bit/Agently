"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";

import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { WorkspaceMissing } from "@/features/workspaces/WorkspaceMissing";
import { ApiError, apiFetch, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import { formatCost, formatCount, formatMonth } from "./format";
import type { AgentUsage, MemberUsage, Totals, Usage } from "./types";
import {
  figureClass,
  figureLabelClass,
  figuresClass,
  figureValueClass,
} from "@/components/surfaces";

type State =
  | { kind: "loading" }
  | { kind: "ready"; usage: Usage }
  | { kind: "missing" }
  | { kind: "error"; message: string };

const cellClass = "border-b border-line px-4 py-2.5 text-left align-top";
const numberClass = `${cellClass} text-right tabular-nums`;

function agentLabel(row: AgentUsage): string {
  if (row.kind === "builder") return "Agent builder (drafts)";
  if (row.kind === "deleted") return "Deleted agents";
  return row.name ?? "Agent";
}

function memberLabel(row: MemberUsage): string {
  return row.email ?? "Former members";
}

type TableProps<T> = {
  caption: string;
  heading: string;
  rows: T[];
  label: (row: T) => string;
  rowKey: (row: T, index: number) => string;
};

function UsageTable<T extends { totals: Totals }>({
  caption,
  heading,
  rows,
  label,
  rowKey,
}: TableProps<T>) {
  return (
    // Scrolls on narrow screens: focusable, so that a keyboard can scroll it too.
    <div
      className="overflow-x-auto rounded-xl border border-line bg-surface"
      role="region"
      aria-label={caption}
      tabIndex={0}
    >
      <table className="w-full border-collapse text-sm">
        <caption className="px-4 pt-4 pb-2 text-left font-medium">{caption}</caption>
        <thead>
          <tr>
            <th scope="col" className={cellClass}>
              {heading}
            </th>
            <th scope="col" className={numberClass}>
              Model calls
            </th>
            <th scope="col" className={numberClass}>
              Tokens in
            </th>
            <th scope="col" className={numberClass}>
              Tokens out
            </th>
            <th scope="col" className={numberClass}>
              Estimated cost
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={rowKey(row, index)}>
              <th scope="row" className={`${cellClass} font-normal break-words`}>
                {label(row)}
              </th>
              <td className={numberClass}>{formatCount(row.totals.calls)}</td>
              <td className={numberClass}>{formatCount(row.totals.input_tokens)}</td>
              <td className={numberClass}>{formatCount(row.totals.output_tokens)}</td>
              <td className={numberClass}>{formatCost(row.totals.cost_nano_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** What the workspace used: owners see everyone's, members their own. Never any content. */
export function UsageView({ id }: { id: string }) {
  const router = usePageRouter();
  const monthId = useId();
  const [month, setMonth] = useState<string | null>(null);
  const [state, setState] = useState<State>({ kind: "loading" });
  // Only the newest request may change the page: an older, slower answer is ignored.
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current;
    setState({ kind: "loading" });
    const query = month ? `?month=${encodeURIComponent(month)}` : "";
    try {
      const { data } = await apiFetch<Usage>(
        `/workspaces/${encodeURIComponent(id)}/usage${query}`,
        { cache: "no-store" },
      );
      if (request === latest.current) setState({ kind: "ready", usage: data });
    } catch (caught) {
      if (request !== latest.current) return;
      const status = caught instanceof ApiError ? caught.status : 0;
      if (status === 401) router.replace("/login");
      else if (status === 404) setState({ kind: "missing" });
      else setState({ kind: "error", message: errorMessage(caught) });
    }
  }, [id, month, router]);

  useEffect(() => {
    void load();
  }, [load]);

  if (state.kind === "missing") return <WorkspaceMissing />;
  const usage = state.kind === "ready" ? state.usage : null;
  const own = usage?.scope === "own";

  return (
    <div className="flex flex-col gap-6">
      <PageHeading title="Usage">Usage</PageHeading>
      <p>
        {usage === null
          ? "Model calls, tokens and estimated costs."
          : own
            ? "Only your own use of this workspace. Owners see everyone's."
            : "Everyone's use of this workspace, by agent and by member."}{" "}
        Counts only: never what anyone wrote. Costs are estimates from the server&apos;s price
        list.
      </p>
      <label htmlFor={monthId} className="flex w-fit flex-col gap-1">
        Month (UTC)
        <input
          id={monthId}
          type="month"
          min="2020-01"
          max="2099-12"
          value={month ?? usage?.month ?? ""}
          onChange={(event) => setMonth(event.target.value || null)}
          className="rounded-md border border-line px-2 py-1"
        />
      </label>
      <p role="status" className="text-sm text-muted">
        {state.kind === "loading" ? "Loading usage…" : ""}
      </p>
      {state.kind === "error" && (
        <ErrorRetry message={state.message} onRetry={() => void load()} />
      )}
      {usage !== null && (
        <>
          <h2 className="text-lg font-semibold">{formatMonth(usage.month)}</h2>
          <dl className={`${figuresClass} sm:grid-cols-3`}>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Model calls</dt>
              <dd className={figureValueClass}>{formatCount(usage.totals.calls)}</dd>
            </div>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Tokens in / out</dt>
              <dd className={figureValueClass}>
                {formatCount(usage.totals.input_tokens)} /{" "}
                {formatCount(usage.totals.output_tokens)}
              </dd>
            </div>
            <div className={figureClass}>
              <dt className={figureLabelClass}>Estimated cost</dt>
              <dd className={figureValueClass}>{formatCost(usage.totals.cost_nano_usd)}</dd>
            </div>
          </dl>
          {usage.totals.unknown_calls > 0 && (
            <p>
              {formatCount(usage.totals.unknown_calls)}{" "}
              {usage.totals.unknown_calls === 1 ? "call" : "calls"} failed, stopped or timed out
              before the provider reported tokens. They are counted as calls, but their tokens
              and cost are unknown.
            </p>
          )}
          {usage.totals.calls === 0 ? (
            <p className="rounded-xl border border-dashed border-line-strong px-5 py-8 text-center text-muted">
              No model calls in this month.
            </p>
          ) : (
            <>
              <UsageTable
                caption={own ? "Your use by agent" : "By agent"}
                heading="Agent"
                rows={usage.by_agent}
                label={agentLabel}
                rowKey={(row, index) => `${row.kind}-${row.agent_id ?? index}`}
              />
              {usage.by_member !== null && (
                <UsageTable
                  caption="By member"
                  heading="Member"
                  rows={usage.by_member}
                  label={memberLabel}
                  rowKey={(row, index) => row.user_id ?? `former-${index}`}
                />
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
