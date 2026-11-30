"use client";

import { useCallback, useEffect, useState } from "react";

import { linkButtonClass } from "@/components/buttonClass";
import { apiFetch, errorMessage } from "@/lib/api";

import { agentsPath } from "./paths";
import type { AgentPage } from "./types";

/** The dashboard's "Agents" figure. Its failure leaves the rest of the dashboard alone. */
export function AgentCount({ workspaceId }: { workspaceId: string }) {
  const path = agentsPath(workspaceId);
  const [total, setTotal] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const { data } = await apiFetch<AgentPage>(`${path}?limit=1`, { cache: "no-store" });
      setTotal(data.total);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }, [path]);

  useEffect(() => {
    void load();
  }, [load]);

  if (error !== null) {
    return (
      <div className="flex flex-col gap-1">
        <p role="alert" className="text-sm text-muted">
          The number of agents could not be loaded. {error}
        </p>
        <button
          type="button"
          onClick={() => {
            // This button goes away while loading: keep focus on the page, not lost.
            document.getElementById("content")?.focus();
            void load();
          }}
          className={linkButtonClass}
        >
          Retry
        </button>
      </div>
    );
  }
  if (total === null) {
    return (
      <span role="status" className="block">
        <span className="sr-only">Loading agents…</span>
        <span aria-hidden="true" className="skeleton mt-1 block h-7 w-10" />
      </span>
    );
  }
  return (
    <>
      <span className="text-xl font-semibold tabular-nums sm:text-2xl">{total}</span>
      <span className="sr-only">{` current ${total === 1 ? "agent" : "agents"}`}</span>
      <span className="block text-xs text-muted">archived not counted</span>
    </>
  );
}
