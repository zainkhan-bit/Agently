import Link from "next/link";
import { type KeyboardEvent, type MouseEvent, useRef, useState } from "react";

import type { Workspace } from "@/features/workspaces/types";

type Props = {
  active: Workspace | undefined;
  workspaces: Workspace[];
  onNavigate: (event: MouseEvent) => void;
};

/** A disclosure with plain links, so it works with ordinary Tab and Enter. */
export function WorkspaceSwitcher({ active, workspaces, onNavigate }: Props) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);

  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Escape" || !open) return;
    event.stopPropagation(); // closes the list only, not the menu around it
    setOpen(false);
    button.current?.focus();
  }

  function choose(event: MouseEvent) {
    setOpen(false);
    onNavigate(event);
  }

  return (
    <div onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        aria-expanded={open}
        aria-controls="workspace-list"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-2 rounded-md border border-line bg-surface px-3 py-2 text-left hover:border-line-strong"
      >
        <span className="min-w-0 break-words">
          <span className="block text-xs text-muted">Workspace</span>{" "}
          <span className="line-clamp-2 text-sm font-medium">{active?.name ?? "None selected"}</span>
        </span>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          className={`size-4 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`}
        >
          <path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      </button>
      <ul
        id="workspace-list"
        hidden={!open}
        className="mt-1 rounded-md border border-line bg-surface p-1 text-sm"
      >
        {workspaces.map((workspace) => {
          const isActive = workspace.id === active?.id;
          return (
            <li key={workspace.id}>
              <Link
                href={`/workspaces/${workspace.id}`}
                onClick={choose}
                aria-current={isActive ? "true" : undefined}
                className={`block rounded px-3 py-1.5 break-words hover:bg-subtle ${
                  isActive ? "font-medium text-accent-ink" : ""
                }`}
              >
                {workspace.name}
              </Link>
            </li>
          );
        })}
        <li>
          <Link
            href="/workspaces"
            onClick={choose}
            className="block rounded px-3 py-1.5 text-muted hover:bg-subtle hover:text-fg"
          >
            New workspace
          </Link>
        </li>
      </ul>
    </div>
  );
}
