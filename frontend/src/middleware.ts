import { NextResponse, type NextRequest } from "next/server";

// Every /api request is proxied to the backend (next.config.ts). Deployed, that is Vercel calling
// Railway: Railway's edge sees Vercel as the client, so the backend could not tell visitors apart
// for its sign-in and signup limits. On Vercel, x-forwarded-for holds the visitor's address and
// Vercel overwrites any copy the visitor sent, so it is passed on in a header of our own, with a
// secret that only Vercel and the backend know (PROXY_SHARED_SECRET). The backend believes the
// address only when the secret matches (backend/app/core/client_ip.py). Elsewhere (local
// development) x-forwarded-for is whatever the client typed, so nothing is passed on.

export const CLIENT_IP_HEADER = "x-agently-client-ip";
export const PROXY_SECRET_HEADER = "x-agently-proxy-secret";

export const config = { matcher: "/api/:path*" };

/** The visitor's address as Vercel reports it, or null. */
export function visitorAddress(headers: Headers): string | null {
  const first = headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  return first ? first : null;
}

export function middleware(request: NextRequest) {
  const headers = new Headers(request.headers);
  // Never pass on copies a visitor sent.
  headers.delete(CLIENT_IP_HEADER);
  headers.delete(PROXY_SECRET_HEADER);
  const secret = process.env.PROXY_SHARED_SECRET;
  const address = visitorAddress(request.headers);
  if (process.env.VERCEL === "1" && secret && address) {
    headers.set(CLIENT_IP_HEADER, address);
    headers.set(PROXY_SECRET_HEADER, secret);
  }
  return NextResponse.next({ request: { headers } });
}
