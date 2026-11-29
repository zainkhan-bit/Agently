import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AgentView } from "@/features/agents/AgentView";
import { WorkspaceSettings } from "@/features/workspaces/WorkspaceSettings";

import { ChatList } from "./ChatList";
import { ChatView } from "./ChatView";
import { parseEvents } from "./stream";
import type { ChatMessage } from "./types";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({
  useRouter: () => router,
  usePathname: () => "/workspaces/w1/agents/a1/conversations/c1",
  useParams: () => ({ id: "w1" }),
}));

const AGENT = "/api/workspaces/w1/agents/a1";
const CHATS = `${AGENT}/conversations`;
const CHAT = `${CHATS}/c1`;
const STREAM = `${CHAT}/messages/stream`;
const agent = {
  id: "a1",
  status: "active",
  version: 2,
  name: "Helper",
  purpose: null,
  description: null,
  instructions: "Be kind.",
};
const message = (sequence: number, role: "user" | "assistant", content: string): ChatMessage => ({
  id: `m${sequence}`,
  sequence,
  role,
  content,
  agent_version: role === "assistant" ? 2 : null,
  request_id: role === "user" ? `r${sequence}` : null,
  created_at: "2026-11-26T10:00:00Z",
  sources: [],
});
const SOURCES = `${AGENT}/sources`;
const document = (status: string) => ({ id: "d1", name: "policy.txt", status });

let routes: Record<string, (init?: RequestInit) => Response | Promise<Response>>;
const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
  const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
  const route = routes[key] ?? routes[`${init?.method ?? "GET"} ${url}`];
  if (!route) throw new Error(`no route for ${key}`);
  return route(init);
});
const confirmMock = vi.fn(() => true);

const fail = (status: number, code: string, text: string) =>
  Response.json({ error: { code, message: text } }, { status });
const page = (items: ChatMessage[], next_before: number | null = null) => () =>
  Response.json({ items, next_before });
const event = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const settle = () => new Promise((resolve) => setTimeout(resolve, 20));
const streamCalls = () => fetchMock.mock.calls.filter(([url]) => url.startsWith(STREAM));
const sentBody = (n = 0) => JSON.parse(String(streamCalls()[n][1]?.body)) as Record<string, string>;
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const STOP = `${CHAT}/messages/stop`;
const stopCalls = () => fetchMock.mock.calls.filter(([url]) => url === STOP);
const stopped = () => new Response(null, { status: 204 });
/** A response that comes only when `release` is called. */
function later() {
  let release!: () => void;
  const done = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { response: async () => (await done, stopped()), release };
}
const composer = () => screen.getByLabelText("Message") as HTMLTextAreaElement;

/** A response whose events arrive one by one, when `push` is called; `end` closes it. */
function live() {
  const encoder = new TextEncoder();
  let control!: ReadableStreamDefaultController<Uint8Array>;
  const body = new ReadableStream<Uint8Array>({
    start(c) {
      control = c;
    },
  });
  return {
    response: (init?: RequestInit) => {
      init?.signal?.addEventListener("abort", () => {
        try {
          control.error(new DOMException("Aborted", "AbortError"));
        } catch {
          // already closed
        }
      });
      return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
    },
    push: (text: string) => control.enqueue(encoder.encode(text)),
    end: () => control.close(),
  };
}

function type(text: string) {
  fireEvent.change(composer(), { target: { value: text } });
}

function view() {
  return render(<ChatView workspaceId="w1" agentId="a1" conversationId="c1" />);
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("confirm", confirmMock);
  routes = {
    "GET /api/workspaces/w1": () => Response.json({ id: "w1", name: "Team", role: "owner" }),
    [`GET ${AGENT}`]: () => Response.json(agent),
    "GET /api/workspaces/w1/agent-builder": () =>
      Response.json({ available: true, disclosure: "none" }),
    [`GET ${CHAT}/messages`]: page([]),
    [`GET ${SOURCES}`]: () => Response.json({ items: [], total: 0 }),
    [`GET ${CHAT}/approvals`]: () => Response.json({ items: [] }),
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
  confirmMock.mockReset().mockReturnValue(true);
  router.replace.mockReset();
  router.push.mockReset();
});

describe("events", () => {
  it("are split at blank lines, also across chunks", () => {
    const text = event("piece", { text: "a\n\nb" }) + event("done", { message: 1, answer: 2 });
    const first = parseEvents(text.slice(0, 10));
    expect(first.events).toEqual([]);
    const all = parseEvents(first.rest + text.slice(10));
    expect(all.events).toEqual([
      { type: "piece", text: "a\n\nb" },
      { type: "done", answer: { message: 1, answer: 2 } },
    ]);
    expect(all.rest).toBe("");
  });
});

describe("plain text", () => {
  const evil = `<script>window.hit=1</script><img src=x onerror="window.hit=1"> **bold** [x](javascript:alert(1))`;

  it("shows stored messages literally", async () => {
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", evil), message(2, "assistant", evil)]);
    const { container } = view();
    expect(await screen.findAllByText(evil)).toHaveLength(2);
    expect(container.querySelector("script, img, a[href^='javascript'], strong")).toBeNull();
    expect("hit" in window).toBe(false);
  });

  it("shows streamed text literally", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    const { container } = view();
    await screen.findByLabelText("Message");
    type("hi");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "hi")));
    stream.push(event("piece", { text: evil }));
    expect(await screen.findByText(evil)).toBeInTheDocument();
    expect(container.querySelector("script, img, a[href^='javascript']")).toBeNull();
    stream.end();
  });
});

describe("chat", () => {
  it("says when there are no messages yet", async () => {
    view();
    expect(screen.getByRole("status")).toHaveTextContent("Loading conversation");
    expect(await screen.findByText(/No messages yet/)).toBeInTheDocument();
    expect(composer()).toBeEnabled();
  });

  it("streams an answer in order and keeps the stored one", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    expect(composer().value).toBe("");
    expect(screen.getByRole("status")).toHaveTextContent("Sending");
    stream.push(event("message", message(1, "user", "Hello")));
    stream.push(event("piece", { text: "Hi " }));
    expect(await screen.findByText("Hi")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("answering");
    stream.push(event("piece", { text: "there" }));
    expect(await screen.findByText("Hi there")).toBeInTheDocument();
    stream.push(
      event("done", { message: message(1, "user", "Hello"), answer: message(2, "assistant", "Hi there") }),
    );
    stream.end();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Answer complete."));
    expect(screen.getAllByText("Hi there")).toHaveLength(1);
    expect(screen.getAllByText("Hello")).toHaveLength(1);
    expect(screen.getByText(/version 2/)).toBeInTheDocument();
    const body = sentBody();
    expect(body.content).toBe("Hello");
    expect(body.request_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(streamCalls()[0][0]).toBe(`${STREAM}?disclosure=none`);
  });

  it("sends once however often it is asked", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    type("Again");
    fireEvent.click(button("Send"));
    fireEvent.keyDown(composer(), { key: "Enter" });
    await settle();
    expect(streamCalls()).toHaveLength(1);
    stream.end();
  });

  it("sends with Enter but not with Shift+Enter", async () => {
    routes[`POST ${STREAM}`] = () => fail(409, "agent_paused", "This agent is paused.");
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.keyDown(composer(), { key: "Enter", shiftKey: true });
    await settle();
    expect(streamCalls()).toHaveLength(0);
    fireEvent.keyDown(composer(), { key: "Enter" });
    await waitFor(() => expect(streamCalls()).toHaveLength(1));
  });

  it("stops an answer and offers to try the same message again", async () => {
    const first = live();
    routes[`POST ${STREAM}`] = first.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    first.push(event("message", message(1, "user", "Hello")));
    first.push(event("piece", { text: "Partial" }));
    await screen.findByText("Partial");
    const stop = later();
    routes[`POST ${STOP}`] = stop.response;
    routes[`GET ${CHAT}/messages`] = () =>
      Response.json({
        items: [{ ...message(1, "user", "Hello"), request_id: sentBody().request_id }],
        next_before: null,
      });
    fireEvent.click(button("Stop answering"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Stopping"));
    expect(streamCalls()[0][1]?.signal?.aborted).toBe(true);
    // Only the answer to this message, and no retry until the server has stopped it.
    expect(JSON.parse(String(stopCalls()[0][1]?.body))).toEqual({ request_id: sentBody().request_id });
    expect(screen.queryByRole("button", { name: "Retry the last message" })).toBeNull();
    stop.release();
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Stopped. No answer was saved."));
    expect(screen.queryByText("Partial")).toBeNull();
    const second = live();
    routes[`POST ${STREAM}`] = second.response;
    fireEvent.click(button("Retry the last message"));
    expect(sentBody(1)).toEqual(sentBody(0));
    second.end();
  });

  it("sends a new message after a stop", async () => {
    const first = live();
    routes[`POST ${STREAM}`] = first.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    first.push(event("message", message(1, "user", "Hello")));
    routes[`POST ${STOP}`] = stopped;
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "Hello")]);
    fireEvent.click(button("Stop answering"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Stopped"));
    routes[`POST ${STREAM}`] = live().response;
    type("Something else");
    expect(button("Send")).toHaveAttribute("aria-disabled", "false");
    fireEvent.click(button("Send"));
    await waitFor(() => expect(streamCalls()).toHaveLength(2));
    expect(sentBody(1).content).toBe("Something else");
    expect(sentBody(1).request_id).not.toBe(sentBody(0).request_id);
  });

  it("shows an answer that was saved although it was stopped", async () => {
    const first = live();
    routes[`POST ${STREAM}`] = first.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    routes[`POST ${STOP}`] = stopped;
    routes[`GET ${CHAT}/messages`] = () => {
      const id = sentBody().request_id;
      return Response.json({
        items: [{ ...message(1, "user", "Hello"), request_id: id }, message(2, "assistant", "Kept")],
        next_before: null,
      });
    };
    fireEvent.click(button("Stop answering"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("saved after all"));
    expect(screen.getByText("Kept")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry the last message" })).toBeNull();
  });

  it("gives the text back when it was stopped before the server kept it", async () => {
    routes[`POST ${STREAM}`] = live().response;
    view();
    await screen.findByLabelText("Message");
    type("Keep me");
    fireEvent.click(button("Send"));
    routes[`POST ${STOP}`] = stopped;
    fireEvent.click(button("Stop answering"));
    await waitFor(() => expect(composer().value).toBe("Keep me"));
    expect(screen.getByRole("status")).toHaveTextContent("Your message was not saved");
    expect(screen.queryByRole("button", { name: "Retry the last message" })).toBeNull();
  });

  it("treats a retry as a message the server may have", async () => {
    // Stopped while sending, but the server had stored it: the reload shows it.
    routes[`POST ${STREAM}`] = live().response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    routes[`POST ${STOP}`] = stopped;
    const kept = () => ({ ...message(1, "user", "Hello"), request_id: sentBody().request_id });
    routes[`GET ${CHAT}/messages`] = () => Response.json({ items: [kept()], next_before: null });
    fireEvent.click(button("Stop answering"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Stopped"));
    routes[`POST ${STREAM}`] = () => fail(409, "answer_in_progress", "The agent is still answering.");
    fireEvent.click(button("Retry the last message"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The agent is still answering.");
    expect(sentBody(1)).toEqual(sentBody(0));
    expect(composer().value).toBe(""); // not offered as a new message
    expect(screen.getByText("Hello")).toBeInTheDocument();
    expect(button("Retry the last message")).toBeInTheDocument();
    const reloads = fetchMock.mock.calls.filter(([url]) => url === `${CHAT}/messages`);
    expect(reloads.length).toBeGreaterThanOrEqual(3); // first load, after the stop, after the refusal
  });

  it("puts refused text back and shows why", async () => {
    routes[`POST ${STREAM}`] = () => fail(429, "rate_limited", "You sent too many messages.");
    view();
    await screen.findByLabelText("Message");
    type("Keep me");
    fireEvent.click(button("Send"));
    await waitFor(() => expect(composer().value).toBe("Keep me"));
    expect(screen.getByRole("status")).toHaveTextContent("You sent too many messages.");
    expect(screen.queryByRole("button", { name: "Retry the last message" })).toBeNull();
  });

  it("shows a failed answer with the reason and a retry of the same request", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "Hello")));
    stream.push(event("piece", { text: "Half" }));
    routes[`GET ${CHAT}/messages`] = () =>
      Response.json({
        items: [{ ...message(1, "user", "Hello"), request_id: sentBody().request_id }],
        next_before: null,
      });
    stream.push(event("error", { code: "provider_timeout", message: "Took too long." }));
    stream.end();
    expect(await screen.findByRole("alert")).toHaveTextContent("Took too long.");
    expect(screen.queryByText("Half")).toBeNull();
    routes[`POST ${STREAM}`] = live().response;
    fireEvent.click(button("Retry the last message"));
    expect(sentBody(1)).toEqual(sentBody(0));
  });

  it("sends a new message after a failure", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "Hello")));
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "Hello")]);
    stream.push(event("error", { code: "provider_timeout", message: "Took too long." }));
    stream.end();
    await screen.findByRole("alert");
    routes[`POST ${STREAM}`] = live().response;
    type("Next");
    fireEvent.click(button("Send"));
    await waitFor(() => expect(streamCalls()).toHaveLength(2));
    expect(sentBody(1).content).toBe("Next");
  });

  it("says that a broken connection may have saved the answer", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "Hello")));
    routes[`GET ${CHAT}/messages`] = () =>
      Response.json({
        items: [{ ...message(1, "user", "Hello"), request_id: sentBody().request_id }],
        next_before: null,
      });
    stream.end();
    expect(await screen.findByRole("alert")).toHaveTextContent("may have been saved");
    expect(button("Retry the last message")).toBeInTheDocument();
  });

  it("offers to repeat an unanswered message after a reload", async () => {
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "Lost")]);
    routes[`POST ${STREAM}`] = live().response;
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Retry the last message" }));
    expect(sentBody()).toEqual({ request_id: "r1", content: "Lost" });
  });

  it("shows earlier messages on request", async () => {
    routes[`GET ${CHAT}/messages`] = (() => {
      let calls = 0;
      return () => {
        calls += 1;
        return calls === 1
          ? Response.json({ items: [message(3, "user", "new")], next_before: 3 })
          : Response.json({ items: [message(1, "user", "old"), message(2, "assistant", "a")], next_before: null });
      };
    })();
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Show earlier messages" }));
    await screen.findByText("old");
    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items[0]).toContain("old");
    expect(items[2]).toContain("new");
    expect(screen.queryByRole("button", { name: "Show earlier messages" })).toBeNull();
  });

  it.each([
    ["paused", "resumed"],
    ["archived", "restored and resumed"],
  ])("cannot send to a %s agent", async (status, until) => {
    routes[`GET ${AGENT}`] = () => Response.json({ ...agent, status });
    view();
    expect(await screen.findByText(new RegExp(`It cannot answer until it is ${until}`))).toBeInTheDocument();
    expect(composer()).toBeDisabled();
    expect(button("Send")).toBeDisabled();
  });

  it("checks the agent again when the server says it was paused", async () => {
    routes[`POST ${STREAM}`] = () => {
      routes[`GET ${AGENT}`] = () => Response.json({ ...agent, status: "paused" });
      return fail(409, "agent_paused", "This agent is paused.");
    };
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    expect(await screen.findByText(/This agent is paused. It cannot answer/)).toBeInTheDocument();
  });

  it("names who receives the messages before anyone types", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "gemini_free" });
    routes[`POST ${STREAM}`] = live().response;
    view();
    const notice = await screen.findByText(/sent to Google Gemini/);
    expect(notice).toHaveTextContent("Your messages, the conversation so far and the agent's instructions");
    expect(composer()).toHaveAttribute("aria-describedby", expect.stringContaining(notice.id));
    type("Hello");
    fireEvent.click(button("Send"));
    expect(streamCalls()[0][0]).toBe(`${STREAM}?disclosure=gemini_free`);
  });

  it("asks again when the notice changed, keeping the text", async () => {
    routes[`POST ${STREAM}`] = () => {
      routes["GET /api/workspaces/w1/agent-builder"] = () =>
        Response.json({ available: true, disclosure: "gemini_paid" });
      return fail(409, "disclosure_changed", "Who receives what you type has changed.");
    };
    view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    expect(await screen.findByText(/sent to Google Gemini/)).toBeInTheDocument();
    expect(composer().value).toBe("Hello");
  });

  it("is off without a provider", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: false, disclosure: "none" });
    view();
    expect(await screen.findByText(/no AI provider is set up/)).toBeInTheDocument();
    expect(composer()).toBeDisabled();
  });

  it("shows a load failure with a retry, and a missing conversation", async () => {
    routes[`GET ${CHAT}/messages`] = () => Promise.reject(new TypeError("down"));
    view();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
    routes[`GET ${CHAT}/messages`] = () => fail(404, "not_found", "Not found.");
    fireEvent.click(button("Retry"));
    expect(await screen.findByRole("heading", { name: "Conversation not found" })).toBeInTheDocument();
  });

  it("deletes after asking", async () => {
    routes[`DELETE ${CHAT}`] = () => new Response(null, { status: 204 });
    view();
    await screen.findByLabelText("Message");
    confirmMock.mockReturnValueOnce(false);
    fireEvent.click(button("Delete permanently"));
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
    fireEvent.click(button("Delete permanently"));
    await waitFor(() =>
      expect(router.replace).toHaveBeenCalledWith("/workspaces/w1/agents/a1/conversations"),
    );
  });

  it("stops the answer when the page is left", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    const { unmount } = view();
    await screen.findByLabelText("Message");
    type("Hello");
    fireEvent.click(button("Send"));
    await waitFor(() => expect(streamCalls()).toHaveLength(1));
    routes[`POST ${STOP}`] = stopped;
    unmount();
    expect(streamCalls()[0][1]?.signal?.aborted).toBe(true);
    const stop = stopCalls()[0];
    expect(stop?.[1]?.keepalive).toBe(true);
    expect(JSON.parse(String(stop?.[1]?.body))).toEqual({ request_id: sentBody().request_id });
  });
});

describe("approvals", () => {
  const APPROVALS = `${CHAT}/approvals`;
  const asked = (status: string, summary: string | null, answer: number | null = null) => ({
    id: "p1",
    tool_name: "save_memory_note",
    status,
    summary,
    expires_at: "2026-11-26T10:10:00Z",
    decided_at: status === "pending" ? null : "2026-11-26T10:01:00Z",
    created_at: "2026-11-26T10:00:00Z",
    message_sequence: 1,
    answer_sequence: answer,
    waiting: answer === null && status !== "discarded",
  });
  const question = message(1, "user", "Remember that I like rye.");
  const reply = { ...message(2, "assistant", "Saved it."), tools_used: ["save_memory_note"] };

  it("shows a paused answer's request with its summary, and blocks new messages", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("Remember that I like rye.");
    fireEvent.click(button("Send"));
    stream.push(event("message", question));
    stream.push(event("piece", { text: "Using a tool." }));
    stream.push(
      event("approval", {
        message: question,
        approvals: [asked("pending", "Save this note to your memory: likes rye")],
      }),
    );
    stream.end();
    expect(
      await screen.findByRole("heading", { name: "Helper asks to use save memory note" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Save this note to your memory: likes rye")).toBeInTheDocument();
    expect(button("Approve")).toBeInTheDocument();
    expect(button("Deny")).toBeInTheDocument();
    expect(composer()).toBeDisabled();
    expect(screen.getByText(/Approve or deny the agent's request above/)).toBeInTheDocument();
  });

  it("approving sends the decision, then streams the rest of the answer", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("pending", "likes rye")] });
    routes[`POST ${APPROVALS}/p1/decision`] = () => Response.json(asked("approved", null));
    const rest = live();
    routes[`POST ${APPROVALS}/continue`] = rest.response;
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => url.startsWith(`${APPROVALS}/continue`))).toBe(
        true,
      ),
    );
    const decision = fetchMock.mock.calls.find(([url]) => url === `${APPROVALS}/p1/decision`);
    expect(JSON.parse(String(decision?.[1]?.body))).toEqual({ approve: true });
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("approved", null, 2)] });
    rest.push(event("piece", { text: "Saved it." }));
    rest.push(event("done", { message: question, answer: reply }));
    rest.end();
    expect(await screen.findByText("Approved: save memory note")).toBeInTheDocument();
    expect(screen.getByText("Used save memory note")).toBeInTheDocument();
    expect(composer()).not.toBeDisabled();
  });

  it("denying sends a denial", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("pending", "likes rye")] });
    routes[`POST ${APPROVALS}/p1/decision`] = () => Response.json(asked("denied", null));
    routes[`POST ${APPROVALS}/continue`] = () =>
      new Response(event("done", { message: question, answer: message(2, "assistant", "OK.") }), {
        headers: { "Content-Type": "text/event-stream" },
      });
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Deny" }));
    await screen.findByText("OK.");
    const decision = fetchMock.mock.calls.find(([url]) => url === `${APPROVALS}/p1/decision`);
    expect(JSON.parse(String(decision?.[1]?.body))).toEqual({ approve: false });
  });

  it("offers to continue an answer whose request expired", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("expired", null)] });
    view();
    expect(await screen.findByText("Expired.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(button("Continue the answer")).toBeInTheDocument();
  });

  it("keeps showing what the agent wrote before it paused", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () =>
      Response.json({ items: [asked("pending", "likes rye")], waiting_text: "Let me note that." });
    view();
    expect(await screen.findByText("Let me note that.")).toBeInTheDocument();
    expect(screen.getByText("Helper (waiting)")).toBeInTheDocument();
  });

  it("can discard a waiting answer, which frees the message box", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("pending", "likes rye")] });
    routes[`POST ${APPROVALS}/discard`] = () => {
      routes[`GET ${APPROVALS}`] = () =>
        Response.json({ items: [{ ...asked("expired", null), waiting: false }] });
      return new Response(null, { status: 204 });
    };
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Discard this answer" }));
    await waitFor(() => expect(composer()).not.toBeDisabled());
    expect(confirmMock).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });

  it("does not block the conversation for requests of an answer that no longer waits", async () => {
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () =>
      Response.json({ items: [{ ...asked("approved", null), waiting: false }] });
    view();
    await screen.findByText("Remember that I like rye.");
    expect(composer()).not.toBeDisabled();
    expect(screen.queryByRole("button", { name: "Continue the answer" })).toBeNull();
  });

  it("shows a summary as text, never as markup", async () => {
    const evil = '<img src=x onerror="window.hit=1">rye';
    routes[`GET ${CHAT}/messages`] = page([question]);
    routes[`GET ${APPROVALS}`] = () => Response.json({ items: [asked("pending", evil)] });
    const { container } = view();
    expect(await screen.findByText(evil)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("tool activity", () => {
  const usedTools = (...tools: string[]) => ({
    ...message(2, "assistant", "It is 391."),
    tools_used: tools,
  });

  it("names the tools an answer used, in plain words, in the history", async () => {
    routes[`GET ${CHAT}/messages`] = page([
      message(1, "user", "What is 17 times 23?"),
      usedTools("calculator", "current_time"),
    ]);
    view();
    expect(await screen.findByText("Used calculator, current time")).toBeInTheDocument();
  });

  it("says nothing for an answer without tools, or from an older server", async () => {
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "Hi"), message(2, "assistant", "Hello")]);
    view();
    await screen.findByText("Hello");
    expect(screen.queryByText(/^Used /)).toBeNull();
  });

  it("appears with the finished answer of a live reply", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("What is 17 times 23?");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "What is 17 times 23?")));
    stream.push(event("piece", { text: "It is" }));
    await screen.findByText("It is");
    expect(screen.queryByText(/^Used /)).toBeNull();
    stream.push(
      event("done", {
        message: message(1, "user", "What is 17 times 23?"),
        answer: usedTools("calculator"),
      }),
    );
    stream.end();
    expect(await screen.findByText("Used calculator")).toBeInTheDocument();
  });
});

describe("sources", () => {
  const cited = (...sources: { name: string | null; page: number | null }[]) => ({
    ...message(2, "assistant", "Delivery takes 3 to 5 days."),
    sources,
  });

  it("are shown under an answer from the history, each document and page once", async () => {
    routes[`GET ${CHAT}/messages`] = page([
      message(1, "user", "How long?"),
      cited(
        { name: "policy.txt", page: null },
        { name: "terms.pdf", page: 3 },
        { name: "policy.txt", page: null },
        { name: null, page: null },
        { name: null, page: null },
      ),
    ]);
    view();
    expect(
      await screen.findByText("Sources: policy.txt; terms.pdf, page 3; deleted document"),
    ).toBeInTheDocument();
  });

  it("are not mentioned for an answer that cites nothing", async () => {
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "Hi"), message(2, "assistant", "Hello")]);
    view();
    await screen.findByText("Hello");
    expect(screen.queryByText(/Sources:/)).toBeNull();
  });

  it("appear only with the finished answer, never while it streams", async () => {
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByLabelText("Message");
    type("How long?");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "How long?")));
    stream.push(event("piece", { text: "Delivery takes" }));
    await screen.findByText("Delivery takes");
    expect(screen.queryByText(/Sources:/)).toBeNull();
    stream.push(
      event("done", {
        message: message(1, "user", "How long?"),
        answer: cited({ name: "policy.txt", page: null }),
      }),
    );
    stream.end();
    expect(await screen.findByText("Sources: policy.txt")).toBeInTheDocument();
  });

  it("show a document name as text, never as markup", async () => {
    routes[`GET ${CHAT}/messages`] = page([
      message(1, "user", "Hi"),
      cited({ name: "<b>bold</b><img src=x onerror=alert(1)>", page: null }),
    ]);
    const { container } = view();
    expect(
      await screen.findByText("Sources: <b>bold</b><img src=x onerror=alert(1)>"),
    ).toBeInTheDocument();
    expect(container.querySelector("b, img")).toBeNull();
  });

  it("make the notice name document excerpts when the agent has ready documents", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "gemini_free" });
    routes[`GET ${SOURCES}`] = () =>
      Response.json({ items: [document("failed"), document("ready")], total: 2 });
    view();
    expect(await screen.findByText(/excerpts of its documents are sent to Google Gemini/)).toBeInTheDocument();
  });

  it("name document excerpts once a document became ready during the conversation", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "gemini_free" });
    let ready = false;
    routes[`GET ${SOURCES}`] = () =>
      Response.json({ items: [document(ready ? "ready" : "processing")], total: 1 });
    const stream = live();
    routes[`POST ${STREAM}`] = stream.response;
    view();
    await screen.findByText(/conversation so far and the agent's instructions are sent/);
    ready = true;
    type("Hi");
    fireEvent.click(button("Send"));
    stream.push(event("message", message(1, "user", "Hi")));
    stream.push(event("done", { message: message(1, "user", "Hi"), answer: message(2, "assistant", "Hello") }));
    stream.end();
    expect(await screen.findByText(/excerpts of its documents are sent to Google Gemini/)).toBeInTheDocument();
  });

  it("keep the usual notice when no document is ready", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "gemini_free" });
    routes[`GET ${SOURCES}`] = () =>
      Response.json({ items: [document("processing")], total: 1 });
    view();
    const notice = await screen.findByText(/sent to Google Gemini/);
    expect(notice).toHaveTextContent("Your messages, the conversation so far and the agent's instructions are");
  });
});

describe("conversation list", () => {
  const conversation = {
    id: "c1",
    agent_id: "a1",
    message_count: 2,
    created_at: "2026-11-26T10:00:00Z",
    updated_at: "2026-11-26T11:00:00Z",
  };

  it("lists the person's conversations and starts a new one", async () => {
    routes[`GET ${CHATS}`] = () => Response.json({ items: [conversation], total: 1 });
    routes[`POST ${CHATS}`] = () => Response.json({ ...conversation, id: "c2" }, { status: 201 });
    render(<ChatList workspaceId="w1" agentId="a1" />);
    expect(await screen.findByRole("link", { name: /Conversation started/ })).toHaveAttribute(
      "href",
      "/workspaces/w1/agents/a1/conversations/c1",
    );
    expect(screen.getByText(/2 messages/)).toBeInTheDocument();
    expect(screen.getByText(/Only you can see your conversations/)).toBeInTheDocument();
    fireEvent.click(button("New conversation"));
    await waitFor(() =>
      expect(router.push).toHaveBeenCalledWith("/workspaces/w1/agents/a1/conversations/c2"),
    );
  });

  it("starts none for a paused agent and says when there are none", async () => {
    routes[`GET ${AGENT}`] = () => Response.json({ ...agent, status: "paused" });
    routes[`GET ${CHATS}`] = () => Response.json({ items: [], total: 0 });
    render(<ChatList workspaceId="w1" agentId="a1" />);
    expect(await screen.findByText("No conversations yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "New conversation" })).toBeNull();
    expect(screen.getByText(/This agent is paused/)).toBeInTheDocument();
  });
});

describe("owners are warned", () => {
  it("that deleting an agent deletes everyone's conversations", async () => {
    render(<AgentView workspaceId="w1" agentId="a1" />);
    expect(await screen.findByText(/everyone's conversations with it/)).toHaveTextContent(
      "you cannot see what you would delete",
    );
    expect(screen.getByRole("link", { name: "Chat with this agent" })).toHaveAttribute(
      "href",
      "/workspaces/w1/agents/a1/conversations",
    );
  });

  it("that deleting a workspace deletes everyone's conversations", async () => {
    routes["GET /api/workspaces/w1/members"] = () => Response.json([]);
    render(<WorkspaceSettings id="w1" />);
    expect(await screen.findByText(/private conversations with them, which you cannot see/)).toBeInTheDocument();
  });
});

describe("memory in chat", () => {
  const MEMORY = `${AGENT}/memory`;
  const memoryOf =
    (enabled: boolean, ...from: (string | null)[]) =>
    () =>
      Response.json({
        enabled,
        max_notes: 30,
        max_chars: 300,
        notes: from.map((conversation, index) => ({
          id: `n${index}`,
          text: `note ${index}`,
          from_conversation: conversation,
          from_sequence: conversation ? 1 : null,
          created_at: "2026-11-29T10:00:00Z",
          updated_at: "2026-11-29T10:00:00Z",
        })),
      });
  const long = "x".repeat(400);

  beforeEach(() => {
    routes[`GET ${CHAT}/messages`] = page([
      message(1, "user", long),
      message(2, "assistant", "Hi"),
    ]);
    routes[`GET ${MEMORY}`] = memoryOf(true);
  });

  it("offers Remember this on the person's own messages only", async () => {
    view();
    await screen.findByText("Hi");
    expect(await screen.findAllByRole("button", { name: "Remember this" })).toHaveLength(1);
  });

  it("offers nothing while memory is off", async () => {
    routes[`GET ${MEMORY}`] = memoryOf(false);
    view();
    await screen.findByText("Hi");
    await settle();
    expect(screen.queryByRole("button", { name: "Remember this" })).toBeNull();
  });

  it("fills the editor with the message cut to the cap and saves it with its source", async () => {
    let body: unknown = null;
    routes[`POST ${CHAT}/remember`] = (init) => {
      body = JSON.parse(String(init?.body));
      return Response.json({}, { status: 201 });
    };
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Remember this" }));
    const editor = screen.getByLabelText("Note to save to your memory") as HTMLTextAreaElement;
    expect(editor.value).toBe("x".repeat(300));
    fireEvent.change(editor, { target: { value: "likes short answers" } });
    fireEvent.click(button("Save note"));
    expect(await screen.findByText("Saved to your memory for this agent.")).toBeInTheDocument();
    expect(body).toEqual({ sequence: 1, text: "likes short answers" });
    expect(screen.queryByLabelText("Note to save to your memory")).toBeNull();
  });

  it("never cuts an emoji in half when filling the editor", async () => {
    routes[`GET ${CHAT}/messages`] = page([message(1, "user", "x".repeat(299) + "😀😀")]);
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Remember this" }));
    const editor = screen.getByLabelText("Note to save to your memory") as HTMLTextAreaElement;
    expect(editor.value).toBe("x".repeat(299) + "😀");
  });

  it("shows the server's refusal and keeps the editor open", async () => {
    routes[`POST ${CHAT}/remember`] = () =>
      fail(422, "memory_secret", "This looks like a password or PIN.");
    view();
    fireEvent.click(await screen.findByRole("button", { name: "Remember this" }));
    fireEvent.click(button("Save note"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This looks like a password or PIN.",
    );
    expect(screen.getByLabelText("Note to save to your memory")).toBeInTheDocument();
  });

  it("offers to delete the notes saved from this conversation, unchecked", async () => {
    routes[`GET ${MEMORY}`] = memoryOf(true, "c1", "c1", "other", null);
    routes[`DELETE ${CHAT}`] = () => new Response(null, { status: 204 });
    view();
    const box = await screen.findByLabelText("Also delete the 2 notes saved from this conversation");
    expect(box).not.toBeChecked();
    fireEvent.click(button("Delete permanently"));
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    const urls = fetchMock.mock.calls.filter(([, i]) => i?.method === "DELETE").map(([u]) => u);
    expect(urls).toEqual([CHAT]);
  });

  it("deletes the notes too when the box is checked", async () => {
    routes[`GET ${MEMORY}`] = memoryOf(true, "c1");
    routes[`DELETE ${CHAT}`] = () => new Response(null, { status: 204 });
    view();
    fireEvent.click(
      await screen.findByLabelText("Also delete the 1 note saved from this conversation"),
    );
    fireEvent.click(button("Delete permanently"));
    await waitFor(() => expect(router.replace).toHaveBeenCalled());
    const urls = fetchMock.mock.calls.filter(([, i]) => i?.method === "DELETE").map(([u]) => u);
    expect(urls).toEqual([`${CHAT}?delete_notes=true`]);
  });

  it("shows no box when no note came from this conversation", async () => {
    routes[`GET ${MEMORY}`] = memoryOf(true, "other");
    view();
    await screen.findByText("Hi");
    await settle();
    expect(screen.queryByLabelText(/Also delete/)).toBeNull();
  });

  it("the notice names memory notes only when they are sent", async () => {
    routes["GET /api/workspaces/w1/agent-builder"] = () =>
      Response.json({ available: true, disclosure: "gemini_free" });
    routes[`GET ${MEMORY}`] = memoryOf(true, null);
    view();
    await waitFor(() => expect(screen.getByText(/your memory notes are sent/)).toBeInTheDocument());
    cleanup();
    routes[`GET ${MEMORY}`] = memoryOf(false, null);
    view();
    await screen.findByText("Hi");
    await settle();
    expect(screen.getByText(/the agent's instructions are sent/)).toBeInTheDocument();
    expect(screen.queryByText(/memory notes/)).toBeNull();
  });
});
