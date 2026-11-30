"use client";

import { type FormEvent, useId, useState } from "react";

import { dangerButtonClass } from "@/components/buttonClass";
import { ApiError, apiSend, errorMessage } from "@/lib/api";
import { clearUnsaved } from "@/lib/unsavedChanges";
import { usePageRouter } from "@/lib/usePageRouter";

const CONFIRM = "delete my account";

/** Deletes the caller's own account for good, after their password and a typed confirmation. */
export function DeleteAccount() {
  const router = usePageRouter();
  const passwordId = useId();
  const confirmId = useId();
  const [password, setPassword] = useState("");
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = password.length > 0 && typed === CONFIRM;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiSend("POST", "/auth/delete-account", { password, confirm: CONFIRM });
      clearUnsaved();
      router.replace("/login");
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) router.replace("/login");
      else setError(errorMessage(caught));
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="delete-account" className="flex flex-col gap-3 border-t border-line pt-6">
      <h2 id="delete-account" className="text-lg font-semibold">
        Delete your account
      </h2>
      <p>This cannot be undone. Deleting your account permanently deletes:</p>
      <ul className="list-disc pl-6">
        <li>your conversations and memory notes, in every workspace;</li>
        <li>every workspace you alone belong to, with its agents and documents.</li>
      </ul>
      <p>
        If you are the only owner of a workspace that has other members, make someone else an
        owner there, or delete that workspace, first. Agents you made in shared workspaces stay
        with those workspaces.
      </p>
      <form onSubmit={(event) => void submit(event)} className="flex flex-col gap-3">
        <label htmlFor={passwordId} className="flex flex-col gap-1.5 text-sm font-medium">
          Your password
          <input
            id={passwordId}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="rounded-md border border-line px-2 py-1"
          />
        </label>
        <label htmlFor={confirmId} className="flex flex-col gap-1.5 text-sm font-medium">
          Type &quot;{CONFIRM}&quot; to confirm
          <input
            id={confirmId}
            type="text"
            autoComplete="off"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            className="rounded-md border border-line px-2 py-1"
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className={dangerButtonClass} disabled={!ready || busy}>
          {busy ? "Deleting…" : "Delete my account for good"}
        </button>
      </form>
    </section>
  );
}
