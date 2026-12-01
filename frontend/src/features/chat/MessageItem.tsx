import { linkButtonClass } from "@/components/buttonClass";
import { toolLabel } from "@/features/agents/tools";

import { formatClock, formatDay, formatTime } from "./time";
import type { Approval, ChatMessage, Source } from "./types";

// One message of a conversation. No hooks and no "use client": the home page draws a static
// example with it on the server, without the chat's own code.

export const textClass = "break-words whitespace-pre-wrap";

export const DECIDED: Record<Approval["status"], string> = {
  pending: "Waiting for your decision",
  approved: "Approved",
  denied: "Denied",
  expired: "Expired",
};

type MessageProps = {
  message: ChatMessage;
  agentName: string;
  onRemember?: () => void;
  /** Requests this answer made and their outcome. */
  decided?: Approval[];
  /** The first message of its day: the day is shown above it. */
  showDay?: boolean;
  /** False for a static example (the home page), whose time would differ by time zone. */
  showTime?: boolean;
};

export function MessageItem({
  message,
  agentName,
  onRemember,
  decided = [],
  showDay = false,
  showTime = true,
}: MessageProps) {
  const mine = message.role === "user";
  // The time is always shown, small, after the name; the full date and the version are in the
  // tooltip, and screen readers get the version too.
  const version = !mine && message.agent_version !== null ? `version ${message.agent_version}` : "";
  const detail = formatTime(message.created_at) + (version ? `, ${version}` : "");
  return (
    <li className="flex flex-col gap-3">
      {showDay && (
        <p className="flex items-center gap-3 text-xs text-muted before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
          {formatDay(message.created_at)}
        </p>
      )}
      <div className={`group relative flex flex-col gap-1.5 ${mine ? "rounded-xl bg-subtle px-4 py-3" : ""}`}>
        <span className="flex flex-wrap items-center gap-x-2 text-sm font-medium">
          {!mine && <span aria-hidden="true" className="size-2 rounded-full bg-accent" />}
          {mine ? "You" : agentName}{" "}
          {showTime && (
            <span title={detail} className="text-xs font-normal text-muted">
              <span aria-hidden="true">· </span>
              {formatClock(message.created_at)}
              {version && <span className="sr-only">, {version}</span>}
            </span>
          )}
        </span>
        <p className={textClass}>{message.content}</p>
        {!mine && message.sources.length > 0 && (
          <p className={`text-xs text-muted ${textClass}`}>
            Sources: {sourceLabels(message.sources).join("; ")}
          </p>
        )}
        {!mine && (message.tools_used?.length ?? 0) > 0 && (
          <p className="text-xs text-muted">Used {message.tools_used!.map(toolLabel).join(", ")}</p>
        )}
        {decided.map((approval) => (
          <p key={approval.id} className="text-xs text-muted">
            {DECIDED[approval.status]}: {toolLabel(approval.tool_name)}
          </p>
        ))}
        {onRemember && (
          // Drawn at the top right, read after the message: it takes no room of its own.
          <button
            type="button"
            onClick={onRemember}
            className={`reveal ${linkButtonClass} absolute top-3 right-4 text-xs`}
          >
            Remember this
          </button>
        )}
      </div>
    </li>
  );
}

/** Each document and page once, first cited first; every deleted document as one. */
export function sourceLabels(sources: Source[]): string[] {
  const labels: string[] = [];
  for (const { name, page } of sources) {
    const label =
      name === null ? "deleted document" : page === null ? name : `${name}, page ${page}`;
    if (!labels.includes(label)) labels.push(label);
  }
  return labels;
}
