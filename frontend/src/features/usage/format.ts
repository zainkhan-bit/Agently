const NANO = 1_000_000_000;

/** Nano-dollars as dollars, with enough places to show a fraction of a cent. */
export function formatCost(nano: number): string {
  if (nano === 0) return "$0.00";
  const dollars = nano / NANO;
  if (dollars < 0.0001) return "under $0.0001";
  return `$${dollars.toFixed(dollars < 1 ? 4 : 2)}`;
}

export function formatCount(value: number): string {
  return value.toLocaleString("en-US");
}

/** "2026-11" as "November 2026", in UTC like the server's months. */
export function formatMonth(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}
