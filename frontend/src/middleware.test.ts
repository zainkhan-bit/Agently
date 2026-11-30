// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CLIENT_IP_HEADER, PROXY_SECRET_HEADER, middleware, visitorAddress } from "./middleware";

afterEach(() => vi.unstubAllEnvs());

/** The request headers the middleware passes on to the rewrite. */
function forwarded(headers: Record<string, string>): Headers {
  const response = middleware(new NextRequest("https://app.example/api/auth/login", { headers }));
  const passed = new Headers();
  const names = response.headers.get("x-middleware-override-headers")?.split(",") ?? [];
  for (const name of names) {
    const value = response.headers.get(`x-middleware-request-${name}`);
    if (value !== null) passed.set(name, value);
  }
  return passed;
}

describe("middleware", () => {
  it("passes the visitor's address and the secret on Vercel", () => {
    vi.stubEnv("VERCEL", "1");
    vi.stubEnv("PROXY_SHARED_SECRET", "s".repeat(40));
    const passed = forwarded({ "x-forwarded-for": "198.51.100.7, 10.0.0.1" });
    expect(passed.get(CLIENT_IP_HEADER)).toBe("198.51.100.7");
    expect(passed.get(PROXY_SECRET_HEADER)).toBe("s".repeat(40));
  });

  it("never passes on copies a visitor sent", () => {
    vi.stubEnv("VERCEL", "1");
    vi.stubEnv("PROXY_SHARED_SECRET", "s".repeat(40));
    const passed = forwarded({
      "x-forwarded-for": "198.51.100.7",
      [CLIENT_IP_HEADER]: "203.0.113.99",
      [PROXY_SECRET_HEADER]: "guess",
    });
    expect(passed.get(CLIENT_IP_HEADER)).toBe("198.51.100.7");
    expect(passed.get(PROXY_SECRET_HEADER)).toBe("s".repeat(40));
  });

  it.each([
    ["off Vercel", { PROXY_SHARED_SECRET: "s".repeat(40) }],
    ["without a secret", { VERCEL: "1" }],
  ])("adds nothing %s, and strips the visitor's copies", (_, env) => {
    for (const [name, value] of Object.entries(env)) vi.stubEnv(name, value);
    const passed = forwarded({
      "x-forwarded-for": "198.51.100.7",
      [CLIENT_IP_HEADER]: "203.0.113.99",
      [PROXY_SECRET_HEADER]: "guess",
    });
    expect(passed.get(CLIENT_IP_HEADER)).toBeNull();
    expect(passed.get(PROXY_SECRET_HEADER)).toBeNull();
  });

  it("reads the first address only", () => {
    expect(visitorAddress(new Headers({ "x-forwarded-for": " 2001:db8::1 , 10.0.0.1" }))).toBe(
      "2001:db8::1",
    );
    expect(visitorAddress(new Headers())).toBeNull();
  });
});
