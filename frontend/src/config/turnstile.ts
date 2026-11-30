// Cloudflare Turnstile, the human check on signup (and on login after repeated failures).
// NEXT_PUBLIC_ values are built into the page: set NEXT_PUBLIC_TURNSTILE_SITE_KEY before
// `npm run build`. Development and tests use Cloudflare's always-passing test site key; a
// production build without a key shows that signup is not available.

/** https://developers.cloudflare.com/turnstile/troubleshooting/testing/ */
export const TURNSTILE_TEST_SITE_KEY = "1x00000000000000000000AA";

export const TURNSTILE_SCRIPT =
  "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

export function turnstileSiteKey(): string | null {
  const key = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY;
  if (key) return key;
  return process.env.NODE_ENV === "production" ? null : TURNSTILE_TEST_SITE_KEY;
}
