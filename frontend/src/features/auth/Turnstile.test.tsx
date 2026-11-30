import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TURNSTILE_TEST_SITE_KEY } from "@/config/turnstile";

import { Turnstile } from "./Turnstile";

afterEach(() => {
  cleanup();
  delete window.turnstile;
  vi.unstubAllEnvs();
});

function fakeCloudflare() {
  const api = { render: vi.fn(() => "widget-1"), remove: vi.fn() };
  window.turnstile = api;
  return api;
}

describe("Turnstile", () => {
  it("renders Cloudflare's widget with the test key outside production", async () => {
    const api = fakeCloudflare();
    const onToken = vi.fn();
    render(<Turnstile action="signup" resetKey={0} onToken={onToken} />);
    await vi.waitFor(() => expect(api.render).toHaveBeenCalledTimes(1));
    const [container, options] = api.render.mock.calls[0] as unknown as [
      HTMLElement,
      Record<string, (value?: string) => void> & { sitekey: string; action: string },
    ];
    expect(container).toBe(screen.getByTestId("turnstile"));
    expect(options.sitekey).toBe(TURNSTILE_TEST_SITE_KEY);
    expect(options.action).toBe("signup");

    options.callback("the-token");
    expect(onToken).toHaveBeenLastCalledWith("the-token");
    options["expired-callback"]();
    expect(onToken).toHaveBeenLastCalledWith(null);
  });

  it("gives a fresh widget on reset and removes it when it goes", async () => {
    const api = fakeCloudflare();
    const view = render(<Turnstile action="login" resetKey={0} onToken={vi.fn()} />);
    await vi.waitFor(() => expect(api.render).toHaveBeenCalledTimes(1));
    view.rerender(<Turnstile action="login" resetKey={1} onToken={vi.fn()} />);
    await vi.waitFor(() => expect(api.render).toHaveBeenCalledTimes(2));
    expect(api.remove).toHaveBeenCalledWith("widget-1");
    view.unmount();
    expect(api.remove).toHaveBeenCalledTimes(2);
  });

  it("offers a fresh widget when Cloudflare's fails", async () => {
    const api = fakeCloudflare();
    const onToken = vi.fn();
    render(<Turnstile action="signup" resetKey={0} onToken={onToken} />);
    await vi.waitFor(() => expect(api.render).toHaveBeenCalledTimes(1));
    const options = (api.render.mock.calls[0] as unknown[])[1] as Record<string, () => void>;
    act(() => options["error-callback"]());
    expect(onToken).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole("alert")).toHaveTextContent("did not work");
    fireEvent.click(screen.getByRole("button", { name: "Try it again" }));
    await vi.waitFor(() => expect(api.render).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("uses the configured site key", async () => {
    vi.stubEnv("NEXT_PUBLIC_TURNSTILE_SITE_KEY", "0x4AAAAAAAsitekey");
    const api = fakeCloudflare();
    render(<Turnstile action="signup" resetKey={0} onToken={vi.fn()} />);
    await vi.waitFor(() => expect(api.render).toHaveBeenCalled());
    expect((api.render.mock.calls[0] as unknown[])[1]).toMatchObject({ sitekey: "0x4AAAAAAAsitekey" });
  });

  it("says so when a production build has no site key", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("NEXT_PUBLIC_TURNSTILE_SITE_KEY", "");
    render(<Turnstile action="signup" resetKey={0} onToken={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("not set up");
  });
});
