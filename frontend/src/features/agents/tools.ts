"use client";

import { useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";

/** A tool from the server's registry. Names are the server's own: a-z, digits and _. */
export type Tool = { name: string; description: string; risk: "low" | "sensitive" };

export type ToolList =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "ready"; tools: Tool[] };

/** On the server only: the tools a member can enable in this workspace. */
export const toolsPath = (workspaceId: string) =>
  `/workspaces/${encodeURIComponent(workspaceId)}/tools`;

/** "current_time" is shown as "current time". */
export const toolLabel = (name: string) => name.replaceAll("_", " ");

export function useToolList(workspaceId: string | undefined): ToolList {
  const [list, setList] = useState<ToolList>({ kind: "loading" });
  useEffect(() => {
    if (workspaceId === undefined) return;
    let current = true;
    apiFetch<{ items: Tool[] }>(toolsPath(workspaceId), { cache: "no-store" })
      .then(({ data }) => current && setList({ kind: "ready", tools: data.items }))
      .catch(() => current && setList({ kind: "error" }));
    return () => {
      current = false;
    };
  }, [workspaceId]);
  return list;
}

/** Whether two lists name the same tools, in any order. */
export function sameTools(first: string[], second: string[]): boolean {
  const a = [...new Set(first)].sort();
  const b = [...new Set(second)].sort();
  return a.length === b.length && a.every((name, index) => name === b[index]);
}
