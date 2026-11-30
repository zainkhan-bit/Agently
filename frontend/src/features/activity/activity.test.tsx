import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ActivityView } from "./ActivityView";
import type { Counts, Run } from "./types";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/workspaces/w1/activity",
  useParams: () => ({ id: "w1" }),
}));

const run = (id: string, more: Partial<Run> = {}): Run => ({
  id,
  agent_id: "a1",
  agent_name: "Helper <b>",
  agent_version: 1,
  status: "succeeded",
  error_code: null,
  started_at: "2026-11-30T10:00:00Z",
  finished_at: "2026-11-30T10:00:02Z",
  duration_ms: 2100,
  tools_used: ["calculator"],
  model_calls: 2,
  cost_nano_usd: 0,
  ...more,
});

const counts: Counts = {
  month: "2026-11",
  runs: 7,
  by_status: {
    running: 0,
    succeeded: 5,
    failed: 1,
    cancelled: 0,
    timed_out: 1,
    waiting_approval: 0,
  },
  people: 2,
  agents: 3,
};

let role = "owner";
let gone = false;
let summaryFails = false;
const failure = (status: number, code: string) =>
  Response.json({ error: { code, message: "Not available." } }, { status });
let pages: Record<string, { items: Run[]; next_before: string | null }>;
const fetchMock = vi.fn(async (url: string) => {
  const [path, query] = url.split("?");
  if (path === "/api/workspaces/w1") return Response.json({ id: "w1", name: "Team", role });
  if (path === "/api/workspaces/w1/activity/summary")
    return summaryFails ? failure(500, "internal_error") : Response.json(counts);
  if (path === "/api/workspaces/w1/activity") {
    if (gone && query) return failure(422, "unknown_cursor");
    return Response.json(pages[query ?? ""]);
  }
  throw new Error(`no route for ${url}`);
});

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  role = "owner";
  gone = false;
  summaryFails = false;
  pages = {
    "": { items: [run("r1"), run("r2", { status: "failed", error_code: "provider_timeout", cost_nano_usd: null })], next_before: "r2" },
    "before=r2": { items: [run("r3", { status: "waiting_approval", duration_ms: null, finished_at: null })], next_before: null },
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
});

describe("ActivityView", () => {
  it("shows the caller's own runs, newest first, without any text", async () => {
    render(<ActivityView id="w1" />);
    const list = await screen.findByRole("list");
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(within(items[0]).getByText("Helper <b>")).toBeTruthy();
    expect(within(items[0]).getByText("Answered")).toBeTruthy();
    expect(within(items[0]).getByText("calculator")).toBeTruthy();
    expect(within(items[0]).getByText("2.1 s")).toBeTruthy();
    expect(within(items[1]).getByText("Failed")).toBeTruthy();
    expect(within(items[1]).getByText("provider timeout")).toBeTruthy();
    expect(within(items[1]).getByText("unknown")).toBeTruthy();
    const link = within(items[0]).getByRole("link", { name: "Your conversations with Helper <b>" });
    expect(link.getAttribute("href")).toBe("/workspaces/w1/agents/a1/conversations");
  });

  it("loads older runs on request", async () => {
    render(<ActivityView id="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show older runs" }));
    expect(await screen.findByText("Waiting for approval")).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Show older runs" })).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("1 older run shown.");
  });

  it("starts again from the newest runs when the page it continued from is gone", async () => {
    gone = true;
    render(<ActivityView id="w1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Show older runs" }));
    await screen.findByText("The list changed, so it starts again from your newest runs.");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });

  it("keeps an owner's own runs when the counts fail", async () => {
    summaryFails = true;
    render(<ActivityView id="w1" />);
    expect(await screen.findAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByRole("heading", { name: /The workspace in/ })).toBeNull();
  });

  it("shows owners the workspace's counts only", async () => {
    render(<ActivityView id="w1" />);
    expect(await screen.findByRole("heading", { name: "The workspace in November 2026" })).toBeTruthy();
    expect(screen.getByText("2 / 3")).toBeTruthy();
  });

  it("never asks for workspace counts for a member", async () => {
    role = "member";
    pages[""] = { items: [], next_before: null };
    render(<ActivityView id="w1" />);
    expect(await screen.findByText("You have not run an agent in this workspace yet.")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /The workspace in/ })).toBeNull();
    const urls = fetchMock.mock.calls.map((call) => String((call as unknown[])[0]));
    expect(urls.some((url) => url.includes("/summary"))).toBe(false);
  });
});
