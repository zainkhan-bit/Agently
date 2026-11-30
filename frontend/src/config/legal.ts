// The Terms and Privacy Policy. DRAFTS written from what the app does, waiting for the owner's
// review (PROJECT_STATUS.md): fill in the bracketed placeholders before the beta opens.
// When either document changes, change `version` here and TERMS_VERSION in
// backend/app/modules/identity/service.py together (a test checks they match): new signups then
// record the new version.

export const legal = {
  version: "2026-11-30",
  updated: "30 November 2026",
  // Placeholders the owner must replace.
  operator: "Zain Khan",
  contactEmail: "muhammadzainkhan009@gmail.com",
  country: "Pakistan",
  databaseRegion: "Singapore (AWS ap-southeast-1)",
  backupDays: "[BACKUP DAYS, e.g. 7]",
  logDays: "[LOG DAYS, e.g. 30]",
  securityPolicy: "https://github.com/zainkhan-bit/Agently/blob/main/SECURITY.md",
} as const;

/** The placeholders still to fill in. A Vercel production build refuses to finish while any
 * remain (next.config.ts), so nobody accepts terms that name "[OPERATOR NAME]". */
export function unfilledPlaceholders(values: Record<string, string> = legal): string[] {
  return Object.entries(values)
    .filter(([, value]) => /^\[.*\]$/.test(value))
    .map(([name]) => name);
}
