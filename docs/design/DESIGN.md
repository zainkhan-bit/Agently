# Agently design direction

Calm, plain and made with care: a tool people return to every day, not a showcase. Warm greys, one deep-green accent, one typeface, thin lines, room to breathe. Nothing here should look like a template for "an AI app".

Screenshots of every page at 1440 px and 390 px, light and dark: `docs/design/before/` (before this pass) and `docs/design/after/`. Both folders are gitignored; regenerate them with `docs/manual-checks/design-screenshots.js` (`SHOTS_DIR=docs/design/before` for the old look, from an earlier commit).

## Critique of the starting point (2026-11-30)

- **Hierarchy.** Everything had the same weight: black 1 px borders around every card, input and button (`border-current`), every link underlined at full strength, every button outlined the same way. The one action that matters on a page (Send, New agent, Create account) looked exactly like Cancel or Delete.
- **Spacing.** Gaps of 4 to 24 px with no rhythm; the content column floated in the middle of wide screens while the sidebar hugged the left edge; the footer was not aligned with anything.
- **Typography.** The system font, a 24 px bold page title and then mostly 16 px regular for everything else. Section headings were barely bigger than body text; dates, counts and hints competed with content.
- **Consistency.** Several hand-written button and card styles (`rounded-md border border-current …`, one card with `border-black/10`), loading states that were a bare "Loading…", lists sometimes as cards and sometimes as plain paragraphs.
- **Colour.** Pure black on pure white, and pure white lines on near-black in dark mode: harsh, and with no accent nothing guided the eye.
- **Empty states.** Single sentences ("No current agents in this workspace. Use New agent to create one."), no shape, no next step.
- **Mobile.** Figures stacked into tall cards that pushed content below the fold; wide tables cut off without a frame.
- **Dashboard.** Two large cards for "Your role" and "Members" and a sentence about agents: little a person would come back for.

## Direction

- **Colour.** A neutral warm-grey base and **one accent, deep green**. No gradients, no glass, no glow, no emoji in the UI. Red only for destructive actions and errors.
- **Type.** **Geist** (self-hosted by `next/font` at build time; no request to Google from browsers), one family. Scale: **13 / 14 / 16 / 20 / 28** px (36 for the home page only). Headings semibold with slightly tight tracking; body 16 px with 1.6 line height; tabular numbers in figures and tables.
- **Space and shape.** Tailwind's 4/8 px scale; generous whitespace between sections (32 to 40 px), tighter inside them. **1 px lines** in a soft grey instead of shadows. Radius **8 px** for controls, **10 px** for panels.
- **Components.** Shared, from tokens: buttons (`primaryButtonClass` for the one main action of a view, `buttonClass` for everything else, `dangerButtonClass` for deleting, `linkButtonClass` for small inline actions), panels and divided lists (`components/surfaces.ts`), rows of figures in one panel, `Loading` skeletons, `AuthFrame`.
- **Copy.** Short, plain, human: "No agents yet.", "No conversations yet. Open one of your agents and ask it something." No hype ("unleash", "supercharge", "magic"); the home tagline is now "Agents that follow your instructions and know your documents."
- **States.** Dashed-outline empty states with a next step; grey skeleton bars instead of spinners for whole pages (with the same words for screen readers); one visible focus ring in the accent colour on everything the keyboard reaches.
- **Chat.** One readable column (680 px). The person's messages sit in a quiet grey block; the agent's answers are plain text under its name with a small green dot, so the two read differently without bubbles everywhere. Sources and tools used are small muted text. The composer is one panel with the notice of who receives what, the help text and Send; deleting the conversation is set apart below a line.
- **Dashboard.** A calm overview: the workspace name and a New agent button; one row of four figures (agents, members with your role, model calls and estimated cost this month); your five most recent answers, each linking to that agent's conversations. Each part loads on its own and shows a dash if it fails.

## Round 2 (2026-12-01)

- **Shell.** On large screens the sidebar is fixed to the window's full height and scrolls on its own; the page scrolls beside it, and the footer sits in the page column. Long emails are cut with an ellipsis (full text in a tooltip; screen readers read it whole).
- **Chat.** The composer (with the status line and Stop answering) is pinned to the bottom of the window; the page keeps focused content clear of it (`scroll-padding-bottom`). A day heading appears where the day changes; each message's time appears on hover, its version only in the tooltip, and screen readers get both. "Remember this" appears on hover or keyboard focus of the person's message; on touch screens these are always shown.
- **Danger zone.** Deleting a conversation or an agent sits in a closed "Danger zone" at the bottom; the warnings and the typed-name confirmation are unchanged inside it.
- **Agent pages.** Tabs: Overview, Chats, Knowledge, Memory, Versions (a navigation of links, the current one marked).
- **Primary buttons** use the same deep green (`--primary`, white text) in light and dark; the lighter green stays for focus rings, current navigation and small marks in dark mode.
- **Home.** No system status for visitors (developers have `/dev/status`, absent from production). Under the buttons, a static example of one answer with its source, drawn with the chat's own message component on the server, with no script and no image.

## Tokens

All in `frontend/src/app/globals.css`, as CSS variables, light and dark from the same names, exposed to Tailwind through `@theme inline` (`bg-surface`, `text-muted`, `border-line`, …). Components never use raw colours.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f8f7f4` | `#161513` | page |
| `--surface` | `#ffffff` | `#1d1c19` | panels, inputs |
| `--subtle` | `#f1efeb` | `#24221f` | sidebar, your chat messages, callouts, skeletons |
| `--line` | `#e4e1db` | `#33302c` | panel borders, dividers |
| `--line-strong` | `#c9c5bd` | `#4a4640` | outlined buttons, dashed empty states |
| `--control` | `#8c877e` | `#77716a` | form control edges (3:1 against the page, WCAG 1.4.11) |
| `--fg` | `#1d1c1a` | `#ecebe7` | text |
| `--muted` | `#625e57` | `#a9a49b` | secondary text (AA on bg, surface and subtle) |
| `--accent` | `#1e5a46` | `#7cc4a3` | primary buttons, focus ring, current navigation |
| `--on-accent` | `#ffffff` | `#0f1f18` | text on the accent |
| `--accent-soft` / `--accent-ink` | `#e5eee9` / `#1a4f3e` | `#1f2e27` / `#8fcfb1` | current navigation item |
| `--danger` / `--danger-soft` | `#a1342b` / `#f8e9e6` | `#f08c80` / `#3a211d` | destructive buttons, errors (`p[role=alert]`) |

Type sizes and radii are set in the same `@theme` block (`--text-*`, `--radius-*`), so `text-sm`, `text-2xl`, `rounded-md`, `rounded-xl` follow the scale above.

## Rules for new pages

- Start from the shared pieces; if a style is needed twice, add it to `components/` rather than copying a class string.
- One primary button per view. Destructive actions use the danger style and sit at the end, below a line.
- Secondary information (dates, counts, hints) is `text-sm text-muted` or smaller; content stays `text-base` in `--fg`.
- Lists of things are one panel with dividers, not a stack of cards.
- Every empty state says what is missing and what to do next.
- Check both schemes and 390 px before calling it done; keep axe clean (the browser checks run it).
