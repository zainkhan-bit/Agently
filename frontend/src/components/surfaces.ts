// Panels and lists, from the design tokens (docs/design/DESIGN.md): 1px lines, no shadows.

/** A bordered panel on the page. */
export const panelClass = "rounded-xl border border-line bg-surface p-5";

/** A list whose rows are separated by lines, inside one panel. */
export const listClass = "divide-y divide-line rounded-xl border border-line bg-surface";

/** A row of such a list. */
export const rowClass = "px-5 py-4";

/** A small section heading above a panel or list. */
export const sectionHeadingClass = "text-sm font-medium text-muted";

/** Quiet secondary text: dates, counts, hints. */
export const metaClass = "text-sm text-muted";

/** A row of figures in one panel, divided by hairlines: add sm:grid-cols-N. */
export const figuresClass = "grid gap-px overflow-hidden rounded-xl border border-line bg-line";

/** One figure of such a row. */
export const figureClass = "flex flex-col gap-1 bg-surface px-5 py-4";

export const figureLabelClass = "text-sm text-muted";

export const figureValueClass = "text-2xl font-semibold tabular-nums";
