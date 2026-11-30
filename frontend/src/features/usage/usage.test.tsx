import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatCost, formatMonth } from "./format";
import type { Usage } from "./types";
import { UsageView } from "./UsageView";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/workspaces/w1/usage",
  useParams: () => ({ id: "w1" }),
}));

const totals = (calls: number, cost = 0, unknown = 0) => ({
  calls,
  input_tokens: calls * 10,
  output_tokens: calls * 5,
  cost_nano_usd: cost,
  unknown_calls: unknown,
});

const owners: Usage = {
  month: "2026-11",
  scope: "workspace",
  totals: totals(5, 2_500_000, 1),
  by_agent: [
    { kind: "agent", agent_id: "a1", name: "Helper", totals: totals(3, 2_000_000) },
    { kind: "builder", agent_id: null, name: null, totals: totals(1) },
    { kind: "deleted", agent_id: null, name: null, totals: totals(1, 500_000) },
  ],
  by_member: [
    { user_id: "u1", email: "owner@example.com", totals: totals(4) },
    { user_id: null, email: null, totals: totals(1) },
  ],
};

let body: Usage;
let status = 200;
const fetchMock = vi.fn(async () =>
  status === 200
    ? Response.json(body)
    : Response.json({ error: { code: "not_found", message: "Not found." } }, { status }),
);

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  body = owners;
  status = 200;
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
});

describe("UsageView", () => {
  it("shows owners the workspace by agent and by member", async () => {
    render(<UsageView id="w1" />);
    expect(await screen.findByRole("heading", { level: 2, name: "November 2026" })).toBeTruthy();
    expect(screen.getByText(/Everyone's use of this workspace/)).toBeTruthy();
    const agents = screen.getByRole("table", { name: "By agent" });
    expect(within(agents).getByRole("rowheader", { name: "Helper" })).toBeTruthy();
    expect(within(agents).getByRole("rowheader", { name: "Agent builder (drafts)" })).toBeTruthy();
    expect(within(agents).getByRole("rowheader", { name: "Deleted agents" })).toBeTruthy();
    const members = screen.getByRole("table", { name: "By member" });
    expect(within(members).getByRole("rowheader", { name: "owner@example.com" })).toBeTruthy();
    expect(within(members).getByRole("rowheader", { name: "Former members" })).toBeTruthy();
    expect(screen.getByText(/1 call failed, stopped or timed out/)).toBeTruthy();
    expect(screen.getByText("$0.0025")).toBeTruthy();
  });

  it("shows members only their own use, without the member list", async () => {
    body = { ...owners, scope: "own", by_member: null };
    render(<UsageView id="w1" />);
    expect(await screen.findByText(/Only your own use of this workspace/)).toBeTruthy();
    expect(screen.getByRole("table", { name: "Your use by agent" })).toBeTruthy();
    expect(screen.queryByRole("table", { name: "By member" })).toBeNull();
  });

  it("asks the server for another month", async () => {
    render(<UsageView id="w1" />);
    const input = await screen.findByLabelText("Month (UTC)");
    fireEvent.change(input, { target: { value: "2026-10" } });
    await screen.findByRole("heading", { level: 2 });
    const urls = fetchMock.mock.calls.map((call) => String((call as unknown[])[0]));
    expect(urls.at(-1)).toBe("/api/workspaces/w1/usage?month=2026-10");
  });

  it("says when a month has no calls", async () => {
    body = { ...owners, totals: totals(0), by_agent: [], by_member: [] };
    render(<UsageView id="w1" />);
    expect(await screen.findByText("No model calls in this month.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("treats an unknown workspace as missing", async () => {
    status = 404;
    render(<UsageView id="w1" />);
    expect(await screen.findByRole("heading", { level: 1 })).toBeTruthy();
    expect(screen.queryByText(/Usage/)).toBeNull();
  });
});

describe("formatting", () => {
  it("shows fractions of a cent and whole months", () => {
    expect(formatCost(0)).toBe("$0.00");
    expect(formatCost(50)).toBe("under $0.0001");
    expect(formatCost(1_500_000_000)).toBe("$1.50");
    expect(formatMonth("2026-01")).toBe("January 2026");
  });
});
