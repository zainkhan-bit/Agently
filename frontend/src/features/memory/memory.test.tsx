import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AgentView } from "@/features/agents/AgentView";

import { MemoryView } from "./MemoryView";
import type { Memory, Note } from "./types";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/workspaces/w1/agents/a1/memory",
  useParams: () => ({ id: "w1" }),
}));

const AGENT = "/api/workspaces/w1/agents/a1";
const MEMORY = `${AGENT}/memory`;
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
const note = (id: string, text: string, more: Partial<Note> = {}): Note => ({
  id,
  text,
  from_conversation: null,
  from_sequence: null,
  created_at: "2026-11-29T10:00:00Z",
  updated_at: "2026-11-29T10:00:00Z",
  ...more,
});

let memory: Memory;
let routes: Record<string, (init?: RequestInit) => Response | Promise<Response>>;
const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
  const route = routes[key];
  if (!route) throw new Error(`no route for ${key}`);
  return route(init);
});
const confirmMock = vi.fn(() => true);
const fail = (status: number, code: string, message: string) =>
  Response.json({ error: { code, message } }, { status });
const sent = (method: string, url: string) =>
  fetchMock.mock.calls
    .filter(([u, init]) => init?.method === method && u === url)
    .map(([, init]) => (init?.body ? JSON.parse(String(init.body)) : null));

async function view() {
  render(<MemoryView workspaceId="w1" agentId="a1" />);
  await screen.findByRole("heading", {
    level: 1,
    name: "Your memory for Helper",
  });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("confirm", confirmMock);
  memory = { enabled: true, max_notes: 30, max_chars: 300, notes: [] };
  routes = {
    "GET /api/workspaces/w1": () => Response.json({ id: "w1", name: "Team", role: "member" }),
    [`GET ${AGENT}`]: () => Response.json(agent),
    "GET /api/workspaces/w1/agent-builder": () =>
      Response.json({ available: true, disclosure: "gemini_free" }),
    [`GET ${MEMORY}`]: () => Response.json(memory),
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
  confirmMock.mockReset().mockReturnValue(true);
});

describe("memory", () => {
  it("is linked from the agent page", async () => {
    routes["GET /api/workspaces/w1/members"] = () => Response.json([]);
    render(<AgentView workspaceId="w1" agentId="a1" />);
    const link = await screen.findByRole("link", { name: "Your memory" });
    expect(link).toHaveAttribute("href", "/workspaces/w1/agents/a1/memory");
  });

  it("explains the empty state, shows the provider notice and starts on", async () => {
    await view();
    expect(await screen.findByText(/No notes yet/)).toHaveTextContent("Remember this");
    expect(screen.getByRole("note")).toHaveTextContent(
      "Your notes are sent with every message you send to this agent. They are sent to Google Gemini. Google may use them",
    );
    expect(screen.getByRole("note")).toHaveTextContent("Don't include personal or confidential");
    expect(screen.getByRole("heading", { name: "Memory is on" })).toBeInTheDocument();
    expect(screen.getByText(/0 of 300 characters · 0 of 30 notes/)).toBeInTheDocument();
  });

  it("adds a note and shows it only after the server saved it", async () => {
    routes[`POST ${MEMORY}/notes`] = () => {
      memory = { ...memory, notes: [note("n1", "prefers bullet points")] };
      return Response.json(memory.notes[0], { status: 201 });
    };
    await view();
    fireEvent.change(await screen.findByLabelText("Note"), {
      target: { value: "prefers bullet points" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByText("prefers bullet points")).toBeInTheDocument();
    expect(sent("POST", `${MEMORY}/notes`)).toEqual([{ text: "prefers bullet points" }]);
    expect(screen.getByLabelText("Note")).toHaveValue("");
    expect(screen.getByRole("status")).toHaveTextContent("The note was saved.");
  });

  it("shows a refused secret and keeps the typed text", async () => {
    routes[`POST ${MEMORY}/notes`] = () =>
      fail(
        422,
        "memory_secret",
        "This looks like a card number. Notes are sent to the AI provider…",
      );
    await view();
    fireEvent.change(await screen.findByLabelText("Note"), {
      target: { value: "card 4111" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This looks like a card number.");
    expect(screen.getByLabelText("Note")).toHaveValue("card 4111");
    expect(screen.getByText(/No notes yet/)).toBeInTheDocument();
  });

  it("a refused change clears the message of the last saved one", async () => {
    let saves = 0;
    routes[`POST ${MEMORY}/notes`] = () => {
      saves += 1;
      if (saves > 1) return fail(422, "memory_secret", "This looks like a password or PIN.");
      memory = { ...memory, notes: [note("n1", "first")] };
      return Response.json(memory.notes[0], { status: 201 });
    };
    await view();
    fireEvent.change(await screen.findByLabelText("Note"), { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByText("The note was saved.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "pin = 1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("password or PIN");
    expect(screen.getByRole("status")).toHaveTextContent("");
  });

  it("a save that worked is not reported as failed when the list cannot be read again", async () => {
    let reads = 0;
    routes[`GET ${MEMORY}`] = () => {
      reads += 1;
      return reads > 1 ? fail(503, "busy", "The server is busy.") : Response.json(memory);
    };
    routes[`POST ${MEMORY}/notes`] = () => Response.json(note("n1", "first"), { status: 201 });
    await view();
    fireEvent.change(await screen.findByLabelText("Note"), { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The note was saved, but the list could not be read again",
    );
    expect(screen.getByLabelText("Note")).toHaveValue("");
  });

  it("edits a note, and cancelling keeps the old text", async () => {
    memory.notes = [note("n1", "old text")];
    routes[`PATCH ${MEMORY}/notes/n1`] = (init) => {
      const { text } = JSON.parse(String(init?.body));
      memory = { ...memory, notes: [note("n1", text)] };
      return Response.json(memory.notes[0]);
    };
    await view();
    fireEvent.click(await screen.findByRole("button", { name: "Edit note 1" }));
    fireEvent.change(screen.getByLabelText("Edit note 1"), {
      target: { value: "dropped" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("old text")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Edit note 1" }));
    fireEvent.change(screen.getByLabelText("Edit note 1"), {
      target: { value: "new text" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(await screen.findByText("new text")).toBeInTheDocument();
    expect(sent("PATCH", `${MEMORY}/notes/n1`)).toEqual([{ text: "new text" }]);
  });

  it("deletes one note after confirmation", async () => {
    memory.notes = [note("n1", "gone soon")];
    routes[`DELETE ${MEMORY}/notes/n1`] = () => {
      memory = { ...memory, notes: [] };
      return new Response(null, { status: 204 });
    };
    await view();
    fireEvent.click(await screen.findByRole("button", { name: "Delete note 1" }));
    await waitFor(() => expect(screen.queryByText("gone soon")).not.toBeInTheDocument());
    expect(confirmMock).toHaveBeenCalled();
  });

  it("turning memory off keeps notes editable but stops new ones", async () => {
    memory.notes = [note("n1", "kept")];
    routes[`PUT ${MEMORY}/settings`] = (init) => {
      memory = { ...memory, enabled: JSON.parse(String(init?.body)).enabled };
      return Response.json(memory);
    };
    await view();
    fireEvent.click(await screen.findByRole("button", { name: "Turn memory off" }));
    expect(await screen.findByRole("heading", { name: "Memory is off" })).toBeInTheDocument();
    expect(sent("PUT", `${MEMORY}/settings`)).toEqual([{ enabled: false }]);
    expect(screen.getByLabelText("Note")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save note" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Edit note 1" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Delete note 1" })).toBeEnabled();
    expect(screen.getByText(/Turn memory on to add notes/)).toBeInTheDocument();
  });

  it("deletes all notes only after the word is typed", async () => {
    memory.notes = [note("n1", "a"), note("n2", "b")];
    routes[`DELETE ${MEMORY}/notes`] = () => {
      memory = { ...memory, notes: [] };
      return new Response(null, { status: 204 });
    };
    await view();
    const button = await screen.findByRole("button", {
      name: "Delete all notes",
    });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Type delete to confirm/), {
      target: { value: "Delete" },
    });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Type delete to confirm/), {
      target: { value: "delete" },
    });
    fireEvent.click(button);
    expect(await screen.findByText(/No notes yet/)).toBeInTheDocument();
    expect(sent("DELETE", `${MEMORY}/notes`)).toHaveLength(1);
  });

  it("at the cap, adding is disabled with the reason", async () => {
    memory = {
      ...memory,
      max_notes: 2,
      notes: [note("n1", "a"), note("n2", "b")],
    };
    await view();
    expect(
      await screen.findByText(/2 of 2 notes. Delete a note to add another/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save note" })).toBeDisabled();
  });

  it("links a note to the conversation it was saved from", async () => {
    memory.notes = [note("n1", "from chat", { from_conversation: "c9", from_sequence: 1 })];
    await view();
    expect(await screen.findByRole("link", { name: "a conversation" })).toHaveAttribute(
      "href",
      "/workspaces/w1/agents/a1/conversations/c9",
    );
  });

  it("shows note text as text, never as markup", async () => {
    memory.notes = [note("n1", "<b>bold</b>")];
    await view();
    expect(await screen.findByText("<b>bold</b>")).toBeInTheDocument();
  });
});
