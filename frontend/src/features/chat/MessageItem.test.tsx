import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProductPreview } from "@/features/home/ProductPreview";

import { MessageItem } from "./MessageItem";
import { formatDay, formatTime, newDay } from "./time";
import type { ChatMessage } from "./types";

afterEach(cleanup);

const answer: ChatMessage = {
  id: "m2",
  sequence: 2,
  role: "assistant",
  content: "We open at ten.",
  agent_version: 3,
  request_id: null,
  created_at: "2026-11-26T10:00:00Z",
  sources: [{ name: "hours.txt", page: 2 }],
};

describe("MessageItem", () => {
  it("shows the day only when asked, and keeps time and version out of sight", () => {
    render(
      <ol>
        <MessageItem message={answer} agentName="Helper" showDay />
      </ol>,
    );
    expect(screen.getByText(formatDay(answer.created_at))).toBeInTheDocument();
    // The version is only in the tooltip and for screen readers, never shown as text.
    const hidden = screen.getByText(`${formatTime(answer.created_at)}, version 3`);
    expect(hidden).toHaveClass("sr-only");
    expect(screen.getByTitle(`${formatTime(answer.created_at)}, version 3`)).toHaveAttribute(
      "aria-hidden",
      "true",
    );
    expect(screen.getByText("Sources: hours.txt, page 2")).toBeInTheDocument();
  });

  it("offers Remember this as a real button that appears on hover or focus", () => {
    const remember = vi.fn();
    render(
      <ol>
        <MessageItem
          message={{ ...answer, role: "user", agent_version: null, sources: [] }}
          agentName="Helper"
          onRemember={remember}
        />
      </ol>,
    );
    expect(screen.queryByText(formatDay(answer.created_at))).toBeNull();
    const button = screen.getByRole("button", { name: "Remember this" });
    expect(button).toHaveClass("reveal");
    fireEvent.click(button);
    expect(remember).toHaveBeenCalled();
  });

  it("knows when the day changes", () => {
    expect(newDay(undefined, "2026-11-26T10:00:00Z")).toBe(true);
    expect(newDay("2026-11-26T10:00:00Z", "2026-11-26T10:05:00Z")).toBe(false);
    expect(newDay("2026-11-26T10:00:00Z", "2026-11-29T10:00:00Z")).toBe(true);
  });
});

describe("ProductPreview", () => {
  it("is a static example: a question, an answer and its source, nothing to click", () => {
    render(<ProductPreview />);
    expect(screen.getByRole("figure", { name: /An example/ })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Example conversation" })).toBeInTheDocument();
    expect(screen.getByText("When do you open on Saturdays?")).toBeInTheDocument();
    expect(screen.getByText("Sources: opening-hours.txt")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
