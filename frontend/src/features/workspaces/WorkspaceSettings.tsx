"use client";

import { useState } from "react";

import { dangerButtonClass } from "@/components/buttonClass";
import { ErrorRetry } from "@/components/ErrorRetry";
import { PageHeading } from "@/components/PageHeading";
import { ApiError, apiFetch, errorMessage } from "@/lib/api";
import { usePageRouter } from "@/lib/usePageRouter";

import { useWorkspace } from "./useWorkspace";
import { WorkspaceMissing } from "./WorkspaceMissing";
import { Loading } from "@/components/Skeleton";

export function WorkspaceSettings({ id }: { id: string }) {
  const router = usePageRouter();
  const { path, state, load } = useWorkspace(id);
  const [typedName, setTypedName] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function remove() {
    setPending(true);
    setDeleteError(null);
    try {
      await apiFetch(path, { method: "DELETE" });
      router.replace("/dashboard");
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) router.replace("/login");
      else if (status === 404) router.replace(path); // already gone: not found there, and the layout refreshes
      else {
        setDeleteError(errorMessage(error));
        setPending(false);
      }
    }
  }

  if (state.kind === "loading") return <Loading label="Loading settings…" />;
  if (state.kind === "missing") return <WorkspaceMissing />;
  if (state.kind === "error") {
    return <ErrorRetry message={state.message} onRetry={() => void load()} />;
  }
  const { workspace, members } = state;
  return (
    <div className="flex flex-col gap-6">
      <PageHeading title={`Settings: ${workspace.name}`}>Workspace settings</PageHeading>
      <div className="-mt-3 flex flex-col text-sm text-muted">
        <p className="break-words whitespace-pre-wrap">{workspace.name}</p>
        <p>Your role: {workspace.role}</p>
      </div>
      <section aria-labelledby="members-heading" className="flex flex-col gap-3">
        <h2 id="members-heading" className="text-lg font-semibold">
          Members
        </h2>
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {members.map((member) => (
            <li key={member.user_id} className="px-5 py-3 break-words">
              {member.email} ({member.role})
            </li>
          ))}
        </ul>
      </section>
      {workspace.role === "owner" && (
        <section aria-labelledby="delete-heading" className="flex flex-col gap-4 border-t border-line pt-6">
          <h2 id="delete-heading" className="text-lg font-semibold">
            Delete workspace
          </h2>
          <p>This permanently deletes the workspace, all its agents, everyone&apos;s private conversations with them, which you cannot see, and everyone&apos;s access to it. Accounts are kept. Type the workspace name to confirm.</p>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Workspace name
            <input
              value={typedName}
              onChange={(event) => setTypedName(event.target.value)}
              autoComplete="off"
              className="rounded-md border border-line px-3 py-2"
            />
          </label>
          {deleteError && <p role="alert">{deleteError}</p>}
          <button
            type="button"
            disabled={pending || typedName !== workspace.name}
            onClick={() => void remove()}
            className={dangerButtonClass}
          >
            Delete permanently
          </button>
        </section>
      )}
    </div>
  );
}
