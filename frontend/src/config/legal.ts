// The Terms and Privacy Policy. DRAFTS written from what the app does, waiting for the owner's
// review (PROJECT_STATUS.md): fill in the bracketed placeholders before the beta opens.
// When either document changes, change `version` here and TERMS_VERSION in
// backend/app/modules/identity/service.py together (a test checks they match): new signups then
// record the new version.

export const legal = {
  version: "2026-12-01",
  updated: "1 December 2026",
  // Placeholders the owner must replace.
  operator: "Zain Khan",
  contactEmail: "muhammadzainkhan009@gmail.com",
  country: "Pakistan",
  databaseRegion: "Singapore (AWS ap-southeast-1)",
  // Neon free plan: a 6-hour restore window, so "about 1 day" at most.
  backupDays: "1",
  // Railway Hobby plan: 7 days of logs (docs.railway.com/reference/logging).
  logDays: "7",
  securityPolicy: "https://github.com/zainkhan-bit/Agently/blob/main/SECURITY.md",
} as const;

/** The placeholders still to fill in. A Vercel production build refuses to finish while any
 * remain (next.config.ts), so nobody accepts terms that name "[OPERATOR NAME]". */
export function unfilledPlaceholders(values: Record<string, string> = legal): string[] {
  return Object.entries(values)
    .filter(([, value]) => /^\[.*\]$/.test(value))
    .map(([name]) => name);
}
