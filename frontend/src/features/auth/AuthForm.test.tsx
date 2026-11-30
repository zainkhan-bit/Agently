import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthForm } from "./AuthForm";

const replace = vi.hoisted(() => vi.fn());
// The widget itself is Cloudflare's: here it passes at once, with a fresh token per reset.
const widget = vi.hoisted(() => ({ renders: 0, pass: true }));
vi.mock("./Turnstile", async () => {
  const { useEffect } = await import("react");
  return {
    Turnstile: ({ resetKey, onToken }: { resetKey: number; onToken: (t: string | null) => void }) => {
      useEffect(() => {
        widget.renders += 1;
        onToken(widget.pass ? `token-${resetKey}` : null);
      }, [resetKey, onToken]);
      return <div data-testid="turnstile" />;
    },
  };
});
vi.mock("next/navigation", () => {
  const router = { replace };
  return { useRouter: () => router };
});

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function apiError(status: number, code: string, message: string, details?: unknown): Response {
  return json(status, { error: { code, message, details } });
}

function respond(response: Response) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function submit(name: string, { accept = true } = {}) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long enough pw" } });
  const box = screen.queryByRole<HTMLInputElement>("checkbox");
  if (box && box.checked !== accept) fireEvent.click(box);
  fireEvent.click(screen.getByRole("button", { name }));
}

beforeEach(() => {
  widget.renders = 0;
  widget.pass = true;
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  replace.mockReset();
});

describe("AuthForm", () => {
  it("registers with same-origin JSON and opens the dashboard", async () => {
    const fetchMock = respond(json(201, { id: "1", email: "a@example.com" }));
    render(<AuthForm mode="register" />);
    submit("Create account");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/register");
    expect(init).toMatchObject({ method: "POST", credentials: "same-origin" });
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({
      email: "a@example.com",
      password: "long enough pw",
      captcha_token: "token-0",
      accept_terms: true,
    });
  });

  it("needs the box ticked before signing up", async () => {
    const fetchMock = respond(json(201, {}));
    render(<AuthForm mode="register" />);
    expect(screen.getByRole("link", { name: "Terms of Use" })).toHaveAttribute("href", "/terms");
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
    submit("Create account", { accept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("18 or older");
    expect(screen.getByRole("checkbox")).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(screen.getByRole("checkbox")).toHaveFocus());
    expect(screen.getByRole("checkbox")).toHaveAttribute("aria-required", "true");
    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox"));

    submit("Create account");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
  });

  it("shows the server's refusal of the box on the box", async () => {
    respond(
      apiError(422, "validation_error", "Some fields are invalid.", [
        { loc: ["body", "accept_terms"], msg: "Accept the Terms and Privacy Policy.", type: "terms_required" },
      ]),
    );
    render(<AuthForm mode="register" />);
    submit("Create account");
    expect(await screen.findByRole("alert")).toHaveTextContent("Accept the Terms");
  });

  it("asks nothing about the terms on sign in", () => {
    render(<AuthForm mode="login" />);
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("keeps signup closed until the human check passes", () => {
    widget.pass = false;
    render(<AuthForm mode="register" />);
    expect(screen.getByTestId("turnstile")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the human check to finish…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create account" })).toBeDisabled();
  });

  it("gets a fresh token for each signup attempt", async () => {
    const fetchMock = respond(apiError(409, "registration_failed", "Could not create an account."));
    render(<AuthForm mode="register" />);
    submit("Create account");
    await screen.findByRole("alert");
    await waitFor(() => expect(screen.getByRole("button", { name: "Create account" })).toBeEnabled());
    fetchMock.mockResolvedValueOnce(json(201, {}));
    submit("Create account");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    const tokens = fetchMock.mock.calls.map(([, init]) => JSON.parse(init.body).captcha_token);
    expect(tokens).toEqual(["token-0", "token-1"]);
  });

  it("signs in without the human check until the server asks for it", async () => {
    const fetchMock = respond(
      apiError(400, "captcha_required", "Please confirm you are a person, then try again."),
    );
    render(<AuthForm mode="login" />);
    expect(screen.queryByTestId("turnstile")).not.toBeInTheDocument();
    submit("Sign in");
    expect(await screen.findByRole("alert")).toHaveTextContent("confirm you are a person");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).not.toHaveProperty("captcha_token");

    expect(screen.getByTestId("turnstile")).toBeInTheDocument();
    // The widget hands over its token after it mounts: wait for it, as a person would.
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled());
    fetchMock.mockResolvedValueOnce(json(200, {}));
    submit("Sign in");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).captcha_token).toMatch(/^token-/);
  });

  it("stores nothing in browser storage after login", async () => {
    respond(json(200, { id: "1", email: "a@example.com" }));
    render(<AuthForm mode="login" />);
    submit("Sign in");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("shows validation messages on their fields", async () => {
    respond(
      apiError(422, "validation_error", "Some fields are invalid.", [
        { loc: ["body", "email"], msg: "Enter a valid email address." },
        { loc: ["body", "password"], msg: "Password must be 12 to 128 characters." },
      ]),
    );
    render(<AuthForm mode="register" />);
    submit("Create account");
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(
      "Password must be 12 to 128 characters.",
    );
    expect(replace).not.toHaveBeenCalled();
  });

  it.each([
    [apiError(409, "registration_failed", "Could not create an account."), "Could not create"],
    [apiError(401, "invalid_credentials", "Email or password is incorrect."), "is incorrect"],
    [apiError(429, "rate_limited", "Too many requests. Please wait."), "Too many requests"],
    [apiError(403, "origin_rejected", "Origin is not allowed."), "not allowed"],
    [new Response("Bad gateway", { status: 502 }), "Could not reach the server"],
  ])("shows the form error for response %#", async (response, text) => {
    respond(response);
    render(<AuthForm mode="login" />);
    submit("Sign in");
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(replace).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
  });

  it("tells a new person when the beta is full", async () => {
    respond(apiError(403, "signup_full", "The beta is full right now, so no new accounts can be made."));
    render(<AuthForm mode="register" />);
    submit("Create account");
    expect(await screen.findByRole("alert")).toHaveTextContent("The beta is full");
    expect(replace).not.toHaveBeenCalled();
  });

  it("shows a message when the network fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<AuthForm mode="login" />);
    submit("Sign in");
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the server");
  });

  it("can be submitted again after a failure", async () => {
    const fetchMock = respond(apiError(401, "invalid_credentials", "Email or password is incorrect."));
    render(<AuthForm mode="login" />);
    submit("Sign in");
    await screen.findByRole("alert");
    fetchMock.mockResolvedValueOnce(json(200, {}));
    submit("Sign in");
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("sends one request for two rapid submits", async () => {
    const fetchMock = respond(json(201, {}));
    const { container } = render(<AuthForm mode="register" />);
    const form = container.querySelector("form")!;
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(screen.getByRole("button", { name: "Creating account…" })).toBeDisabled();
    await waitFor(() => expect(replace).toHaveBeenCalled());
    fireEvent.submit(form); // after success, before the next page has loaded
    expect(screen.getByRole("button")).toBeDisabled();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
