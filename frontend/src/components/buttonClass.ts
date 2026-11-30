// Buttons, from the design tokens (docs/design/DESIGN.md). One primary action per view at most.
const base =
  "inline-flex items-center justify-center gap-2 self-start rounded-md border px-3.5 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50";

/** The everyday button: quiet, outlined. */
export const buttonClass = `${base} border-line-strong bg-surface text-fg hover:bg-subtle`;

/** The one main action of a view (Create, Send, Save). */
export const primaryButtonClass = `${base} border-primary bg-primary text-on-primary hover:border-primary-hover hover:bg-primary-hover`;

/** Actions that delete or cannot be undone. */
export const dangerButtonClass = `${base} border-line-strong bg-surface text-danger hover:border-danger hover:bg-danger-soft`;

/** A button that reads as a link (small inline actions). */
export const linkButtonClass =
  "self-start text-sm text-muted underline hover:text-fg disabled:opacity-50";
