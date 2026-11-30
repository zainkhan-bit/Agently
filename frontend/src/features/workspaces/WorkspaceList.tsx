"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { primaryButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { ApiError, apiFetch, apiPost, errorMessage, fieldErrors } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import type { Workspace } from "./types";
import { Loading } from "@/components/Skeleton";

type State =
  | { kind: "loading" }
  | { kind: "ready"; workspaces: Workspace[] }
  | { kind: "error"; message: string };

export function WorkspaceList() {
  const router = usePageRouter();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [nameError, setNameError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const { data } = await apiFetch<Workspace[]>("/workspaces", { cache: "no-store" });
      setState({ kind: "ready", workspaces: data });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) router.replace("/login");
      else setState({ kind: "error", message: errorMessage(error) });
    }
  }, [router]);

  useEffect(() => {
    void load();
  }, [load]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true;
    const name = new FormData(event.currentTarget).get("name");
    setPending(true);
    setNameError(null);
    try {
      const { data } = await apiPost<Workspace>("/workspaces", { name });
      router.push(`/workspaces/${data.id}`);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        router.replace("/login");
        return;
      }
      setNameError(fieldErrors(error).name ?? errorMessage(error));
      inFlight.current = false;
      setPending(false);
    }
  }

  if (state.kind === "loading") return <Loading label="Loading workspaces…" />;
  if (state.kind === "error") {
    return <ErrorRetry message={state.message} onRetry={() => void load()} />;
  }
  const empty = state.workspaces.length === 0;
  return (
    <div className="flex flex-col gap-6">
      <PageHeading>Workspaces</PageHeading>
      {empty ? (
        <p>You have no workspaces yet. Create your first workspace.</p>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {state.workspaces.map((workspace) => (
            <li key={workspace.id} className="px-5 py-3.5 break-words">
              <Link href={`/workspaces/${workspace.id}`} className="underline">
                {workspace.name}
              </Link>{" "}
              ({workspace.role})
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={create} noValidate className="flex flex-col gap-4">
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          New workspace name
          <input
            name="name"
            autoComplete="off"
            aria-invalid={Boolean(nameError)}
            aria-describedby={nameError ? "name-error" : undefined}
            className="rounded-md border border-line px-3 py-2"
          />
        </label>
        {nameError && (
          <p id="name-error" role="alert">
            {nameError}
          </p>
        )}
        <button type="submit" disabled={pending} className={primaryButtonClass}>
          {pending ? "Creating…" : "Create workspace"}
        </button>
      </form>
    </div>
  );
}
