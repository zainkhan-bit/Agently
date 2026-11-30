"use client";

import Link from "next/link";
import { focusContentOnFollow } from "@/lib/focusContent";

import { agentPath, chatsPath, knowledgePath, memoryPath, versionsPath } from "./paths";

export type AgentTab = "overview" | "chats" | "knowledge" | "memory" | "versions";

/** The sections of one agent, as tabs above its pages. Each is a real page, so these are links. */
export function AgentTabs({
  workspaceId,
  agentId,
  current,
}: {
  workspaceId: string;
  agentId: string;
  current: AgentTab;
}) {
  const tabs: [AgentTab, string, string][] = [
    ["overview", "Overview", agentPath(workspaceId, agentId)],
    ["chats", "Chats", chatsPath(workspaceId, agentId)],
    ["knowledge", "Knowledge", knowledgePath(workspaceId, agentId)],
    ["memory", "Memory", memoryPath(workspaceId, agentId)],
    ["versions", "Versions", versionsPath(workspaceId, agentId)],
  ];
  return (
    <nav aria-label="Agent sections" className="-mt-2 overflow-x-auto border-b border-line">
      <ul className="flex gap-5 text-sm whitespace-nowrap">
        {tabs.map(([key, label, href]) => (
          <li key={key}>
            <Link
              href={href}
              onClick={focusContentOnFollow}
              aria-current={key === current ? "page" : undefined}
              className={`-mb-px block border-b-2 pb-2 ${
                key === current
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
  );
}
