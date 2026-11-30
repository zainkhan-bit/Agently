/** A stored time in the reader's own time zone and language. */
export function formatTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "at an unknown time";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Just the clock time, for messages under a day heading. */
export function formatClock(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "at an unknown time";
  return date.toLocaleTimeString(undefined, { timeStyle: "short" });
}

/** The day a message was sent, shown once where the day changes. */
export function formatDay(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown day";
  return date.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

/** True when two stored times fall on different days, for the reader. */
export function newDay(previous: string | undefined, current: string): boolean {
  if (previous === undefined) return true;
  return new Date(previous).toDateString() !== new Date(current).toDateString();
}
