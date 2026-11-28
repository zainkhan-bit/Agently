import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AgentView } from "@/features/agents/AgentView";

import { KnowledgeView } from "./KnowledgeView";
import type { KnowledgeSource } from "./types";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/workspaces/w1/agents/a1/knowledge",
  useParams: () => ({ id: "w1" }),
}));

const AGENT = "/api/workspaces/w1/agents/a1";
const SOURCES = `${AGENT}/sources`;
const agent = {
  id: "a1",
  status: "active",
  version: 1,
  name: "Helper",
  purpose: null,
  description: null,
  instructions: "Be kind.",
  general_answers: false,
};
const source = (id: string, more: Partial<KnowledgeSource> = {}): KnowledgeSource => ({
  id,
  agent_id: "a1",
  name: `${id}.txt`,
  kind: "txt",
  size_bytes: 2_048,
  status: "ready",
  error_code: null,
  error_message: null,
  created_at: "2026-11-28T10:00:00Z",
  updated_at: "2026-11-28T10:00:00Z",
  ...more,
});

let routes: Record<string, (init?: RequestInit) => Response | Promise<Response>>;
const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
  const route = routes[key];
  if (!route) throw new Error(`no route for ${key}`);
  return route(init);
});
const confirmMock = vi.fn(() => true);
const listed = (...items: KnowledgeSource[]) => () => Response.json({ items, total: items.length });
const fail = (status: number, code: string, message: string) =>
  Response.json({ error: { code, message } }, { status });
const calls = (method: string) => fetchMock.mock.calls.filter(([, init]) => init?.method === method);
const listCalls = () =>
  fetchMock.mock.calls.filter(([url, init]) => !init?.method && url.startsWith(SOURCES));
const fileInput = () => screen.getByLabelText("Document to add") as HTMLInputElement;

function choose(name = "Petal & Pine.txt", type = "text/plain") {
  const file = new File(["Delivery takes 3 to 5 days."], name, { type });
  fireEvent.change(fileInput(), { target: { files: [file] } });
  return file;
}

async function view() {
  const rendered = render(<KnowledgeView workspaceId="w1" agentId="a1" />);
  await screen.findByRole("heading", { level: 1, name: "Knowledge of Helper" });
  return rendered;
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("confirm", confirmMock);
  routes = {
    "GET /api/workspaces/w1": () => Response.json({ id: "w1", name: "Team", role: "member" }),
    [`GET ${AGENT}`]: () => Response.json(agent),
    "GET /api/workspaces/w1/agent-builder": () =>
      Response.json({ available: true, disclosure: "gemini_free" }),
    [`GET ${SOURCES}`]: listed(),
  };
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
  confirmMock.mockReset().mockReturnValue(true);
});

describe("knowledge", () => {
  it("is linked from the agent page", async () => {
    routes["GET /api/workspaces/w1/members"] = () => Response.json([]);
    render(<AgentView workspaceId="w1" agentId="a1" />);
    const link = await screen.findByRole("link", { name: "Knowledge" });
    expect(link).toHaveAttribute("href", "/workspaces/w1/agents/a1/knowledge");
  });

  it("invites the first upload when there are no documents", async () => {
    await view();
    expect(await screen.findByText(/No documents yet/)).toBeInTheDocument();
  });

  it("lists each document with its size, time and status in words", async () => {
    routes[`GET ${SOURCES}`] = listed(
      source("a", { status: "pending" }),
      source("b", { status: "processing", size_bytes: 3_500_000, kind: "pdf", name: "b.pdf" }),
      source("c"),
      source("d", { status: "failed", error_message: "The file is damaged or not readable." }),
    );
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await view();
    for (const text of [
      "a.txt",
      "Waiting to be processed",
      "b.pdf",
      "Processing…",
      "Ready",
      "Failed: The file is damaged or not readable.",
      "2 KB",
      "3.5 MB",
    ]) {
      expect((await screen.findAllByText(text, { exact: false })).length).toBeGreaterThan(0);
    }
  });

  it("says before any upload that excerpts go to the provider", async () => {
    await view();
    const notice = await screen.findByText(/excerpts of these documents are sent to Google Gemini/);
    expect(notice).toHaveTextContent("Google may use them");
    expect(notice).toHaveTextContent("Don't include personal or confidential information.");
    const position = notice.compareDocumentPosition(fileInput());
    expect(position & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("does not upload while the notice is unknown", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "something_new" });
    await view();
    await waitFor(() => expect(fileInput()).toBeDisabled());
  });

  it("uploads the file itself with its name, then shows it", async () => {
    let added = false;
    routes[`POST ${SOURCES}`] = () => {
      added = true;
      return Response.json(source("n", { name: "Petal & Pine.txt", status: "pending" }), {
        status: 201,
      });
    };
    routes[`GET ${SOURCES}`] = () =>
      added
        ? listed(source("n", { name: "Petal & Pine.txt", status: "pending" }))()
        : listed()();
    await view();
    const file = choose();
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByText("Petal & Pine.txt")).toBeInTheDocument();
    const [, init] = calls("POST")[0];
    expect(init?.body).toBe(file);
    const headers = init?.headers as Record<string, string>;
    expect(headers["X-File-Name"]).toBe("Petal%20%26%20Pine.txt");
    expect(headers["Content-Type"]).toBe("text/plain");
    expect(await screen.findByRole("status")).toHaveTextContent(/Petal & Pine.txt was added/);
  });

  it("allows one upload at a time", async () => {
    let release!: () => void;
    routes[`POST ${SOURCES}`] = () =>
      new Promise<Response>((resolve) => {
        release = () => resolve(Response.json(source("n"), { status: 201 }));
      });
    await view();
    choose();
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByRole("button", { name: "Uploading…" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Uploading…" }));
    expect(calls("POST")).toHaveLength(1);
    await act(async () => release());
  });

  it("shows why the server refused a file", async () => {
    routes[`POST ${SOURCES}`] = () => fail(415, "file_type_unsupported", "Only PDF, DOCX, TXT and Markdown files can be added.");
    await view();
    choose("photo.png", "image/png");
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF, DOCX, TXT and Markdown files can be added.");
  });

  it("asks to choose a file first", async () => {
    await view();
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a file first.");
    expect(calls("POST")).toHaveLength(0);
  });

  it("checks again while a document is processing, and stops once all are done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let processing = true;
    routes[`GET ${SOURCES}`] = () =>
      listed(source("a", { status: processing ? "processing" : "ready" }))();
    await view();
    await screen.findByText("Processing…");
    processing = false;
    await act(async () => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("a.txt is ready.");
    const after = listCalls().length;
    await act(async () => vi.advanceTimersByTimeAsync(10_000));
    expect(listCalls()).toHaveLength(after);
  });

  it("keeps checking after one check failed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reads = 0;
    routes[`GET ${SOURCES}`] = () => {
      reads += 1;
      if (reads === 2) return fail(503, "busy", "Busy.");
      return listed(source("a", { status: reads === 1 ? "processing" : "ready" }))();
    };
    await view();
    await screen.findByText("Processing…");
    await act(async () => vi.advanceTimersByTimeAsync(3_000));
    await act(async () => vi.advanceTimersByTimeAsync(3_000));
    expect(await screen.findByText("Ready")).toBeInTheDocument();
  });

  it("deletes only after confirming", async () => {
    routes[`GET ${SOURCES}`] = listed(source("a"));
    routes[`DELETE ${SOURCES}/a`] = () => {
      routes[`GET ${SOURCES}`] = listed();
      return new Response(null, { status: 204 });
    };
    await view();
    confirmMock.mockReturnValueOnce(false);
    fireEvent.click(await screen.findByRole("button", { name: "Delete a.txt" }));
    expect(calls("DELETE")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Delete a.txt" }));
    await waitFor(() => expect(screen.queryByText("a.txt")).toBeNull());
    expect(confirmMock).toHaveBeenLastCalledWith(expect.stringContaining("a.txt"));
  });

  it("says when a delete failed and keeps the document", async () => {
    routes[`GET ${SOURCES}`] = listed(source("a"));
    routes[`DELETE ${SOURCES}/a`] = () => fail(503, "busy", "The server is busy. Please try again.");
    await view();
    fireEvent.click(await screen.findByRole("button", { name: "Delete a.txt" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("busy");
    expect(screen.getByText("a.txt")).toBeInTheDocument();
  });

  it("offers a retry when the list cannot be read", async () => {
    let broken = true;
    routes[`GET ${SOURCES}`] = () =>
      broken ? fail(400, "bad", "Could not read the documents.") : listed(source("a"))();
    await view();
    expect(await screen.findByText("Could not read the documents.")).toBeInTheDocument();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("a.txt")).toBeInTheDocument();
  });

  it("shows document names as text, never as markup", async () => {
    routes[`GET ${SOURCES}`] = listed(source("a", { name: "<img src=x onerror=alert(1)>.txt" }));
    const { container } = await view();
    expect(await screen.findByText("<img src=x onerror=alert(1)>.txt")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});
