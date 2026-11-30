import type { NextConfig } from "next";

import { unfilledPlaceholders } from "./src/config/legal";

// The Terms and Privacy Policy are drafts with placeholders until the owner fills them in.
// Vercel sets VERCEL_ENV=production only for production deployments: previews and local builds go on.
if (process.env.VERCEL_ENV === "production") {
  const missing = unfilledPlaceholders();
  if (missing.length > 0) {
    throw new Error(`Fill in frontend/src/config/legal.ts before a production deploy: ${missing.join(", ")}`);
  }
}

// The browser only talks to the frontend origin; /api/* is proxied to the backend so
// session cookies stay first-party (ADR-0003). BACKEND_URL is server-side only.
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

// On the frontend's own responses. Proxied /api responses keep the backend's headers, which set
// the same ones (backend/app/core/security_headers.py). A Content-Security-Policy is not set yet:
// it should start in report-only mode, because a strict one can block the app's own scripts.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
