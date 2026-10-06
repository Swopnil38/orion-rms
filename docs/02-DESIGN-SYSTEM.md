# ORION — Design System

**Version:** 1.0 · **Date:** 2026-10-04
**Implements:** PRD v2.0 §6 (accessibility) and the v1.0 brand direction (dark navy + coral, Inter, Radix, Phosphor).
**Lives in code at:** `frontend/src/styles/tokens.css` (tokens), `frontend/src/app/globals.css` `@theme` block (Tailwind v4 mapping), `frontend/src/components/ui/` (primitives).

This document is the source of truth. If code and this document disagree, fix one of them in the same PR; never let them drift.

---

## 1. Principles

1. **Speed first.** Staff surfaces are tools used under pressure with greasy fingers. Common actions are ≤ 2 taps, targets are big, nothing animates in the way.
2. **Calm by default, loud when it matters.** Mostly neutral UI so that the few urgent signals (allergy, red ticket, offline, declined card) are unmistakable.
3. **Role-appropriate density.** One design language, two densities: _Touch_ (POS, KDS, Host, Staff) and _Desk_ (Manager, Kitchen Admin, HQ).
4. **Intelligence is ambient.** Recommendations appear where the decision is made, always with a "why", never as modal interruptions.
5. **Never make staff wonder "is this working?"** Every async action has a visible state: pending, saved, failed (with retry), offline-queued.
6. **Accessible is not optional.** WCAG 2.2 AA everywhere. Colour is never the only signal.

---

## 2. Design tokens

Tokens are CSS custom properties on `:root`, with a dark theme on `[data-theme="dark"]` and `prefers-color-scheme`. Components use **semantic** tokens only; **primitive** tokens exist only to define semantics. Never hard-code a hex value or pixel size in a component.

### 2.1 Colour — primitives

| Scale                     | 50      | 100     | 200     | 300     | 400     | 500     | 600     | 700     | 800     | 900     | 950     |
| ------------------------- | ------- | ------- | ------- | ------- | ------- | ------- | ------- | ------- | ------- | ------- | ------- |
| **navy** (brand)          | #F2F5FA | #E1E8F3 | #C3D0E6 | #94A9CF | #6380B3 | #3F5D96 | #2E477A | #233863 | #1A2A4D | #121E38 | #0B1324 |
| **coral** (accent)        | #FFF3F1 | #FFE3DE | #FFC7BD | #FF9F8F | #FF6F59 | #F2513A | #D93B25 | #B32D1B | #8F2517 | #741F15 | #420E08 |
| **slate** (neutral)       | #F8FAFC | #F1F5F9 | #E2E8F0 | #CBD5E1 | #94A3B8 | #64748B | #475569 | #334155 | #1E293B | #0F172A | #020617 |
| **green**                 | #F0FDF4 | #DCFCE7 | #BBF7D0 | #86EFAC | #4ADE80 | #22C55E | #16A34A | #15803D | #166534 | #14532D | #052E16 |
| **amber**                 | #FFFBEB | #FEF3C7 | #FDE68A | #FCD34D | #FBBF24 | #F59E0B | #D97706 | #B45309 | #92400E | #78350F | #451A03 |
| **orange**                | #FFF7ED | #FFEDD5 | #FED7AA | #FDBA74 | #FB923C | #F97316 | #EA580C | #C2410C | #9A3412 | #7C2D12 | #431407 |
| **red**                   | #FEF2F2 | #FEE2E2 | #FECACA | #FCA5A5 | #F87171 | #EF4444 | #DC2626 | #B91C1C | #991B1B | #7F1D1D | #450A0A |
| **blue** (info)           | #EFF6FF | #DBEAFE | #BFDBFE | #93C5FD | #60A5FA | #3B82F6 | #2563EB | #1D4ED8 | #1E40AF | #1E3A8A | #172554 |
| **violet** (intelligence) | #F5F3FF | #EDE9FE | #DDD6FE | #C4B5FD | #A78BFA | #8B5CF6 | #7C3AED | #6D28D9 | #5B21B6 | #4C1D95 | #2E1065 |

Coral is the brand accent, used for primary actions and brand moments. It is deliberately distinct from **red**, which is reserved for danger and errors. Violet marks AI-generated content and recommendations so users always know what came from ORION's intelligence.

### 2.2 Colour — semantic tokens

| Token                        | Light                  | Dark                    | Use                                               |
| ---------------------------- | ---------------------- | ----------------------- | ------------------------------------------------- |
| `--bg`                       | slate-50               | navy-950                | App background                                    |
| `--surface`                  | #FFFFFF                | navy-900                | Cards, panels, sheets                             |
| `--surface-raised`           | #FFFFFF                | navy-800                | Popovers, menus, dialogs                          |
| `--surface-sunken`           | slate-100              | #08101F                 | Wells, table headers, inputs on surface           |
| `--border`                   | slate-200              | navy-800                | Default borders, dividers                         |
| `--border-strong`            | slate-300              | navy-700                | Inputs, focusable outlines                        |
| `--text`                     | slate-900              | slate-50                | Primary text                                      |
| `--text-muted`               | slate-600              | slate-400               | Secondary text, labels                            |
| `--text-subtle`              | slate-500              | slate-500               | Placeholders, disabled (never for essential info) |
| `--text-inverse`             | #FFFFFF                | slate-900               | Text on solid brand/status fills                  |
| `--brand`                    | navy-800               | navy-300                | Brand chrome: sidebar, headers, logo              |
| `--brand-fg`                 | #FFFFFF                | navy-950                | Text on `--brand`                                 |
| `--primary`                  | coral-600              | coral-500               | Primary buttons, active states                    |
| `--primary-hover`            | coral-700              | coral-400               |                                                   |
| `--primary-fg`               | #FFFFFF                | #FFFFFF / navy-950      | Text on primary (verify contrast per theme)       |
| `--focus-ring`               | blue-600               | blue-400                | Focus outline (2 px, offset 2 px)                 |
| `--success` / `--success-bg` | green-700 / green-50   | green-400 / green-950   | Paid, saved, on time                              |
| `--warning` / `--warning-bg` | amber-700 / amber-50   | amber-400 / amber-950   | Attention soon                                    |
| `--danger` / `--danger-bg`   | red-700 / red-50       | red-400 / red-950       | Errors, destructive, allergy                      |
| `--info` / `--info-bg`       | blue-700 / blue-50     | blue-400 / blue-950     | Neutral information                               |
| `--ai` / `--ai-bg`           | violet-700 / violet-50 | violet-300 / violet-950 | AI recommendations, assistant                     |

All text/background pairs must meet **4.5:1** (normal text) or **3:1** (≥ 18 px bold / 24 px, UI component boundaries). CI runs an automated contrast check on the token pairs.

### 2.3 Domain colour tokens

Operational states have fixed tokens so every surface reads the same way.

**Ticket age (KDS-03)** — each also changes the ticket header label and icon, never colour alone:

| Token              | Fill                                               | Meaning   |
| ------------------ | -------------------------------------------------- | --------- |
| `--ticket-fresh`   | green-600                                          | 0–5 min   |
| `--ticket-aging`   | amber-500                                          | 5–10 min  |
| `--ticket-late`    | orange-600                                         | 10–15 min |
| `--ticket-overdue` | red-600 + pulsing border (respects reduced motion) | 15+ min   |

**Table state (FOH-02)**:

| State          | Token               | Fill (light)                  | Icon         |
| -------------- | ------------------- | ----------------------------- | ------------ |
| Available      | `--table-available` | slate-100, border slate-300   | none         |
| Reserved soon  | `--table-reserved`  | blue-100, border blue-500     | clock        |
| Seated         | `--table-seated`    | navy-100, border navy-500     | users        |
| Ordered        | `--table-ordered`   | violet-100, border violet-500 | receipt      |
| Mains out      | `--table-served`    | green-100, border green-600   | fork-knife   |
| Check dropped  | `--table-check`     | amber-100, border amber-600   | money        |
| Needs cleaning | `--table-dirty`     | orange-100, border orange-600 | broom        |
| Paid           | `--table-served`    | green-100, border green-600   | check-circle |

Table fills stay light in both themes; text and icons on a table use `--table-fg` (slate-900).

**Allergy** uses `--danger` fill with `--text-inverse` and the warning-octagon icon; it is the only element allowed to use a solid red band on KDS and POS.

### 2.4 Typography

- **Font:** Inter (variable, self-hosted via `next/font`), `font-feature-settings: "cv11", "ss01", "tnum"` on numeric contexts (prices, timers, quantities always use tabular numerals).
- **Mono:** JetBrains Mono for IDs, codes, logs.

| Token               | Size / line-height | Weight | Use                              |
| ------------------- | ------------------ | ------ | -------------------------------- |
| `--text-display`    | 36 / 44            | 700    | Dashboard hero numbers           |
| `--text-h1`         | 28 / 36            | 700    | Page title                       |
| `--text-h2`         | 22 / 30            | 600    | Section title                    |
| `--text-h3`         | 18 / 26            | 600    | Card title                       |
| `--text-body`       | 15 / 22            | 400    | Default text (Desk)              |
| `--text-body-touch` | 17 / 24            | 400    | Default text (Touch)             |
| `--text-label`      | 13 / 18            | 500    | Form labels, table headers       |
| `--text-caption`    | 12 / 16            | 400    | Metadata (min size anywhere)     |
| `--text-kds-item`   | 22 / 28            | 600    | KDS item lines (readable at 2 m) |
| `--text-kds-header` | 26 / 32            | 700    | KDS ticket header (table, timer) |

Minimum text size: 12 px anywhere, 15 px for body on Desk, 17 px on Touch.

### 2.5 Spacing, sizing, radius, elevation

**Spacing scale (4 px base):** `--space-0` 0 · `1` 4 · `2` 8 · `3` 12 · `4` 16 · `5` 20 · `6` 24 · `8` 32 · `10` 40 · `12` 48 · `16` 64. Use only these.

**Touch targets:** `--target-desk` 36 px min (with 44 px hit area via padding) · `--target-touch` 56 px · `--target-kds` 64 px.

**Radius:** `--radius-sm` 8 px (inputs, chips, nav items) · `--radius-md` 12 px (buttons) · `--radius-lg` 20 px (cards, tables, sheets, dialogs) · `--radius-full` (pills, avatars).

**Elevation** (light; dark uses border + lighter surface instead of heavy shadows):

- `--shadow-1`: 0 1px 2px rgb(15 23 42 / .04), 0 2px 8px rgb(15 23 42 / .05) — cards, tables, primary and secondary buttons
- `--shadow-2`: 0 6px 16px rgb(15 23 42 / .10) — popovers, dropdowns, chart tooltips
- `--shadow-3`: 0 16px 40px rgb(15 23 42 / .18) — dialogs, sheets

**Z-index:** base 0 · sticky 10 · dropdown 20 · sheet 30 · dialog 40 · toast 50 · offline-banner 60.

### 2.6 Motion

- Durations: `--motion-fast` 120 ms (hover, press) · `--motion-base` 200 ms (enter/exit) · `--motion-slow` 320 ms (sheets).
- Easing: `--ease-out` cubic-bezier(0.2, 0, 0, 1) for enter; `--ease-in` cubic-bezier(0.4, 0, 1, 1) for exit.
- `prefers-reduced-motion: reduce` disables all non-essential motion, including the overdue-ticket pulse (replaced by a thicker border).
- Never animate layout on POS/KDS during service (no reflowing lists when a ticket is bumped; collapse instantly).

### 2.7 Iconography

Phosphor Icons (`@phosphor-icons/react`), **regular** weight on Desk, **bold** on Touch, sizes 16 / 20 / 24 / 32. Icon-only buttons always have an accessible label and a tooltip on Desk. Restaurant-specific icons not in Phosphor are added as SVG components in `components/icons/` drawn on the same 256 grid and stroke.

---

## 3. Layout guidelines

### 3.1 Breakpoints

| Name  | Min width | Typical device                 |
| ----- | --------- | ------------------------------ |
| `sm`  | 640       | Large phone                    |
| `md`  | 768       | Small tablet portrait          |
| `lg`  | 1024      | Tablet landscape (POS default) |
| `xl`  | 1280      | Laptop                         |
| `2xl` | 1536      | Desktop, wall-mounted KDS      |

Mobile-first. Every surface works from 360 px wide unless the surface is tablet-only (POS, KDS), which declares a minimum of 1024 × 768 landscape and shows a "rotate device" screen below that.

### 3.2 Surface layouts

**Desk shell (Manager, Kitchen Admin, HQ)**

- Left sidebar 248 px (collapsible to 64 px icon rail) on `--sidebar-bg`, items grouped under small section labels (Insights, Service, People, Guests, Money, Admin; Today stands alone at the top), the active item filled with `--sidebar-active` and a coral edge, filled icon; top bar 56 px with location switcher, global search (⌘K), alerts bell, assistant button, user menu.
- Content max width 1440 px, 32 px padding (16 px below `md`). 12-column grid, 24 px gutters.
- Page anatomy: page header (title, description, primary action at right) → filters bar → content. One primary action per page.
- Below `lg`: sidebar becomes a drawer; tables become stacked cards.

**POS (Touch, landscape)**

- Three regions: **category rail** (left, 160 px), **item grid** (centre, fluid, 4–6 columns of 120 px+ tiles), **check panel** (right, 380 px) with seats, items, totals and the send/pay buttons pinned at the bottom.
- Top status strip 48 px: location, server name, table, connectivity/sync indicator, clock.
- Primary actions (Send, Pay) are full-width in the check panel, 64 px tall, always visible without scrolling.
- Modifiers open in a right-side sheet over the item grid, never a centred modal that hides the check.

**KDS (Touch, landscape, wall or counter)**

- Horizontal row of ticket columns, each 320 px wide, newest right; wraps to a second row on `2xl`. Header bar 56 px: station name, open ticket count, all-day toggle, clock.
- High-contrast dark theme is the default for KDS (kitchens are bright; dark reduces glare and burn-in). Text never smaller than `--text-kds-item`.
- Bump targets are the whole ticket header (64 px) plus per-item rows.

**Host (Touch, landscape)**

- Split: floor map (left, fluid) and a tabbed list (right, 400 px): Upcoming reservations / Waitlist / Seated.

**Staff app (phone PWA)**

- Bottom tab bar (Schedule, Time clock, Requests, Me), 64 px, safe-area aware. Single column, cards.

**Guest web (R3)**

- Brandable per restaurant (logo, accent colour overriding `--primary` only after a contrast check). Single column, max width 560 px, sticky cart/checkout bar.

### 3.3 Content and data display

- **Numbers:** tabular numerals, right-aligned in tables, currency formatted per location locale (`Intl.NumberFormat`), negative amounts with a minus sign and `--danger` text where they signal a problem.
- **Time:** relative for recency ("4 min ago") with absolute on hover; timers as `mm:ss` under one hour, `h:mm` above.
- **Empty states:** icon, one sentence on what goes here, and the action that fills it.
- **Loading:** skeletons matching final layout for page loads; inline spinners only inside the button that triggered the action; never block the whole POS.
- **Errors:** say what happened and what to do, in plain words ("Card declined. Try another card or tender."). Never show raw error codes to staff; include a copyable reference ID for support.

### 3.4 Writing style

Sentence case for all UI text. Verbs on buttons ("Send course", "Approve PO"), not "OK"/"Submit". Restaurant vocabulary where staff use it: covers, 86, fire, comp, expo, all day.

---

## 4. Component styling

Primitives are built on **Radix UI** via **shadcn/ui** (copied into `components/ui/`, then restyled with ORION tokens). Composite components live in `components/<domain>/`. Each component has an example on the gallery page at `/dev/components` (dev builds only) and states listed below must all be implemented.

Every interactive component supports: default, hover, active/pressed, focus-visible (2 px `--focus-ring`, 2 px offset), disabled, and, where relevant, loading and error.

### 4.1 Buttons

| Variant     | Fill                            | Text             | Use                                           |
| ----------- | ------------------------------- | ---------------- | --------------------------------------------- |
| `primary`   | `--primary`                     | `--primary-fg`   | The one main action per view                  |
| `secondary` | `--surface` + `--border-strong` | `--text`         | Other actions                                 |
| `ghost`     | transparent                     | `--text`         | Toolbars, low emphasis                        |
| `danger`    | `--danger`                      | `--text-inverse` | Destructive (void, delete) — always confirmed |
| `ai`        | `--ai-bg` + `--ai` border       | `--ai`           | Accept an AI recommendation                   |

Sizes: `sm` 32 px · `md` 40 px (Desk default) · `lg` 56 px (Touch default) · `xl` 64 px (POS Send/Pay, KDS bump). Loading state keeps width and shows a spinner in place of the leading icon; the button is disabled while loading to prevent double-submit.

### 4.2 Inputs and forms

- Height 40 px Desk, 56 px Touch; `--radius-sm`; border `--border-strong`; background `--surface`; focus ring as above.
- Label above field (`--text-label`), helper text below (`--text-caption`, muted), error replaces helper in `--danger` with an icon and `aria-describedby`.
- Money inputs: currency prefix, numeric keypad on touch, stored as minor units.
- PIN pad: 3 × 4 grid of 72 px keys, masked dots, auto-submit on final digit, shake + message on failure.
- Forms validate on blur and on submit (Zod schemas shared with API types); server errors map onto fields.

### 4.3 Cards and panels

`--surface`, `--radius-lg`, 1 px `--border` and `--shadow-1` (light; dark relies on the border), padding `--space-5`/`--space-6`. Card header: title (`--text-h3`), optional description, actions at right.

**Stat card (dashboards):** label, value (`--text-display`, tabular, tight tracking), delta vs comparison as a pill with arrow icon + tone background + text ("+12% vs last Sat"), optional `Sparkline` of the last 14 days. **Headline card (reports):** same weight; the lead metric (net sales) is filled `--brand` with `--brand-fg` text.

**Recommendation card (AI):** left 3 px `--ai` border, sparkle icon + domain name ("ATLAS"), headline, one-line "Why" with expandable detail (inputs, confidence), actions: Approve (`ai` button) / Edit / Dismiss. Dismiss asks for an optional one-tap reason.

### 4.4 Data tables (Desk)

TanStack Table. Rounded `--radius-lg` container with `--shadow-1`; sticky header on `--surface-sunken` with caption-size uppercase labels, 48 px rows (36 px compact option), zebra off, row hover `--surface-sunken`. Sortable columns show an arrow; numeric columns right-aligned. A `TFoot` row group carries totals (top rule, sunken fill). Pagination or virtual scroll for > 100 rows. Bulk select with a contextual action bar. Below `lg`, rows render as cards with the 3–4 most important fields.

### 4.5 Navigation

Sidebar items 40 px, icon + label, active item uses `--primary` 3 px left indicator and `--surface` 10% overlay. Tabs: underline style, 44 px tall, 2 px `--primary` indicator, active tab semibold. Breadcrumbs on pages deeper than two levels.

### 4.6 Overlays

- **Dialog:** centred, max 560 px, `--radius-lg`, `--shadow-3`, focus-trapped, Esc closes (except destructive confirmations mid-action).
- **Sheet:** slides from right (Desk, POS modifiers) or bottom (phone), `--motion-slow`.
- **Confirmation for destructive actions:** names the object ("Void 2 × Ribeye on table 12?") and the consequence; the confirm button repeats the verb.
- **Toast:** bottom-right Desk, top-centre Touch; auto-dismiss 5 s for success, persistent for errors; max 3 visible.

### 4.7 Status and feedback

- **Badge/chip:** `--radius-full`, 24 px tall, status bg + status text tokens, always with text (and icon for urgent states).
- **Connectivity indicator (POS/KDS/Host):** green dot "Online"; amber "Syncing 3…"; full-width amber banner "Offline — orders are saved and will send when you're back online" (z `offline-banner`). Never red unless data is actually at risk.
- **Approval prompt (manager PIN):** inline sheet stating what needs approval and why, PIN pad, "Approve" / "Cancel".

### 4.8 Domain components

| Component                 | Key styling rules                                                                                                                                                                                                                                          |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **MenuItemTile** (POS)    | 120 × 96 px min, name (2 lines max, 15 px semibold), price tabular bottom-right, category colour strip top (from a 12-colour category palette derived from primitives), 86'd = 40% opacity + "86" badge + not tappable, allergen icons row when configured |
| **CheckLine** (POS)       | Seat chip, qty, name, modifiers indented muted, price right; unsent items have a dashed left border; sent items solid; voided strikethrough + muted                                                                                                        |
| **Ticket** (KDS)          | Header in ticket-age colour with table/order no., server, timer; items 22 px with qty first; modifiers in `--warning` text when they change the dish ("NO ONION"); allergy band; course separators                                                         |
| **FloorTable** (Host/POS) | Shape (round/square/rect) drawn to scale, table number centred 18 px bold, state fill + icon, party size and timer beneath; selected = 3 px `--focus-ring`                                                                                                 |
| **ShiftBlock** (Schedule) | Role colour fill (light tint) with role name, time range, employee; conflict = `--warning` stripe + icon with tooltip listing conflicts                                                                                                                    |
| **ForecastChart**         | Actual = solid `--brand` line; forecast = dashed `--ai` line with shaded confidence band at 15% opacity                                                                                                                                                    |
| **AssistantPanel**        | Right-side sheet 420 px; user messages right-aligned on `--surface-sunken`; assistant messages left with violet sparkle avatar; data tables inline; draft actions shown as recommendation cards                                                            |

### 4.9 Charts

Parts live in `frontend/src/components/charts`. `TrendChart` (area, optional dashed comparison), `ColumnChart` (peak bar in `--chart-2`) and `PairedColumnChart` (two columns per bucket, `--chart-1` then `--chart-2`, with a text legend, used for revenue against expenses) use Recharts; `Sparkline`, `BarList` (ranked bars) and `MixBar` (share of a whole) are plain SVG/HTML. Series colours come from the chart tokens `--chart-1` to `--chart-7` (navy, coral, green, amber, violet, blue, slate; lighter in dark mode), gridlines `--chart-grid`, axis labels `--text-caption` muted, tooltips `--surface-raised` with `--shadow-2`. Every chart sits in a `ChartFrame`: one image with a summary sentence plus the same figures as a visually hidden table. Only chart data a page already loads; never decorate with invented numbers.

---

## 5. Accessibility checklist (per component and page)

- Contrast meets §2.2 in both themes.
- Every interactive element reachable and operable by keyboard on Desk surfaces; visible focus.
- Semantic HTML first (button, a, table, label); Radix handles ARIA for composites.
- Icon-only controls have `aria-label`.
- Status changes that matter (ticket arrived, payment result, offline) are announced via an `aria-live="polite"` region (`assertive` for errors and allergy).
- Colour is never the only carrier of meaning (ticket age, table state, deltas all have text/icon).
- Respect `prefers-reduced-motion` and `prefers-color-scheme`; manual theme toggle per device.
- Automated: axe-core runs in Playwright on every page in CI; zero critical/serious violations allowed.

---

## 6. Implementation notes

- Tokens: `tokens.css` defines primitives and semantics; the `@theme` block in `globals.css` maps semantics to Tailwind v4 theme keys (`bg-surface`, `text-muted`, `bg-primary`, `outline-focus`) and removes Tailwind's default palette, so raw palette classes like `bg-red-500` do not exist. An ESLint rule also reports raw palette classes, inline hex colours and arbitrary pixel values (`frontend/eslint.config.mjs`, tested in `eslint-rules.test.ts`).
- Density: wrap a surface in `<DensityProvider value="touch|desk">`; components read it to pick size defaults.
- Theme: `data-theme` attribute on `<html>`; KDS forces `dark`.
- Adding a token or component variant requires updating this document in the same PR.
