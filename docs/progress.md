# ORION build progress

Tracks every PRD feature ID (CLAUDE.md §4). Status: Not started · In progress · In review · Done.
Update this file in the same PR as the work.

## R0 — Foundation

| Item | Status | PR |
|---|---|---|
| Monorepo layout (Architecture §3), docs in `docs/` | Done | #1 |
| Docker Compose stack: Postgres, Redis, MinIO, Mailpit, backend, worker, beat, frontend | Done (not yet run with Docker) | #1 |
| Django: core, tenancy, accounts, audit; session + PIN auth, devices, permissions, error shape, idempotency, event bus | Done | #1 |
| Tenant-isolation and permission-coverage test harnesses | Done | #1 |
| Next.js: tokens, Tailwind mapping, density/theme, primitives, Desk + Touch shells, login, location picker, typed API client | Done | #1 |
| CI running `make check`, e2e journeys, image builds; import-linter; ESLint token rules | Done | #1 |
| `seed_demo` with Demo Bistro | Done (sales history lands with R1) | #1 |
| `docs/progress.md`, `docs/decisions-log.md`, ADRs 0001–0009 | Done | #1 |

## Feature IDs

| ID | Release | Feature | Status | PR |
|---|---|---|---|---|
| PLT-01 | R0 | Organizations, brands, locations | Done | #1 |
| PLT-02 | R0 | Authentication | Done; MFA (TOTP, owners and GMs) done in R2 | #1, #12 |
| PLT-03 | R0 | Roles and permissions | Done | #1 |
| PLT-04 | R0 | Device registration | Done | #1 |
| PLT-05 | R1 | Audit log | Done (API and screens) | reports PR, frontend PR |
| PLT-06 | R1 | Notifications | Done (API and screens) | #3, frontend PR |
| MNU-01 | R1 | Menu structure | Done (API and screens) | #2, frontend PR |
| MNU-02 | R1 | Items | Done (API and screens) | #2, frontend PR |
| MNU-03 | R1 | Modifiers | Done (API and screens) | #2, frontend PR |
| MNU-04 | R1 | Recipes | Done (API and screens) | #3, frontend PR |
| MNU-05 | R1 | 86 list | Done (API and screens) | #2, frontend PR |
| POS-01 | R1 | Order entry | Done (API and screens) | #5, frontend PR |
| POS-02 | R1 | Tables and checks | Done (API and screens) | #5, frontend PR |
| POS-03 | R1 | Course firing | Done (API and screens) | #5, frontend PR |
| POS-04 | R1 | Payments | Done (API and screens) | #6, #12, frontend PR |
| POS-05 | R1 | Discounts, voids, comps | Done (API and screens) | #5, frontend PR |
| POS-06 | R1 | Taxes and service charges | Done (API and screens) | #2, #5, frontend PR |
| POS-07 | R1 | Receipts | Done (API and screens) | #6, frontend PR |
| POS-08 | R1 | Cash management | Done (API and screens) | #6, frontend PR |
| POS-09 | R1 | Offline resilience | Done (API and screens) | frontend PR |
| KDS-01 | R1 | Station routing | Done (API and screens) | #7, frontend PR |
| KDS-02 | R1 | Live tickets | Done (API and screens) | #7, frontend PR |
| KDS-03 | R1 | Ticket aging | Done (API and screens) | #7, frontend PR |
| KDS-04 | R1 | Allergy acknowledgement | Done (API and screens) | #7, frontend PR |
| KDS-05 | R1 | Bump, recall, all-day view | Done (API and screens) | #7, frontend PR |
| KDS-08 | R1 | Counter order call-out (expo) | Done (API: counter-orders list and collect; screens: Counter orders tab on the expo station and `/kds/call`; no audible chime) | this PR |
| KDS-06 | R1 | Prep list & waste log | Done (API and screens) | #3, frontend PR |
| FOH-01 | R1 | Floor plan editor | Done (API and screens) | #4, frontend PR |
| FOH-02 | R1 | Live floor map | Done (API and screens) | #4, frontend PR |
| FOH-03 | R1 | Reservations | Done (API and screens) | #4, frontend PR |
| FOH-04 | R1 | Waitlist | Done (API and screens) | #4, frontend PR |
| INV-01 | R1 | Ingredients | Done (API and screens) | #3, frontend PR |
| INV-02 | R1 | Stock ledger | Done (API and screens) | #3, frontend PR |
| INV-03 | R1 | Real-time depletion | Done (API and screens) | #3, frontend PR |
| INV-04 | R1 | Suppliers & purchase orders | Done (API and screens) | #3, frontend PR |
| INV-05 | R1 | Stock counts | Done (API and screens) | #3, frontend PR |
| INV-06 | R1 | Prep production | Done (API and screens) | #3, frontend PR |
| STF-01 | R1 | Employees | Done (API and screens) | #8, frontend PR |
| STF-02 | R1 | Availability & time off | Done (API and screens) | #8, frontend PR |
| STF-03 | R1 | Schedule builder | Done (API and screens) | #8, frontend PR |
| STF-04 | R1 | Shift swaps & open shifts | Done (API and screens) | #8, frontend PR |
| STF-05 | R1 | Time clock | Done (API and screens) | #8, frontend PR |
| STF-06 | R1 | Timesheets & tips | Done (API and screens) | #8, reports PR, frontend PR |
| GST-01 | R1 | Guest records | Done (API and screens) | #4, frontend PR |
| GST-06 | R1 | Privacy | Done (API and screens) | #4, frontend PR |
| FIN-01 | R1 | End-of-day report | Done (API and screens) | reports PR, frontend PR |
| FIN-02 | R1 | Live dashboard | Done (API and screens) | reports PR, frontend PR |
| FIN-03 | R1 | Report exports | Done (API and screens) | reports PR, frontend PR |
| INT-01 | R1 | Stripe (Terminal + Payment Element + webhooks) | Done (Stripe adapter + fake; Terminal and Payment Element flows; live keys not used) | #6, #13 |
| INT-02 | R1 | Email provider (SendGrid or SMTP) | Done (email adapter + fake) | #3 |
| INT-03 | R1 | Twilio | Done (Twilio adapter + fake, inbound STOP/START) | #3 |
| INT-04 | R1 | ESC/POS printers via print bridge | Done (backend: printers, bridge tokens, receipt and kitchen chit jobs rendered to ESC/POS, pull queue with leases and retries; bridge client and protocol in `docs/print-bridge.md`; fake printer for tests; desk Settings > Printers and Print queue screens, Print receipt on the closed check and Print chit on KDS tickets through the offline outbox; no automatic chit when a KDS screen goes offline; browser-to-printer drivers in `frontend/src/lib/print`: Epson ePOS and Star WebPRNT over the LAN with a fake driver, per-printer `driver`/`host`/`use_https`, browser claim/report endpoints, automatic fallback to the bridge queue; Epson and Star wire formats not yet verified on real hardware) | this PR, frontend PR |
| PLT-07 | R2 | Alerts feed | Done (API and screens) | #11, this PR |
| KDS-07 | R2 | Kitchen pacing (NEXUS) | Done (API; pacing alerts in the alerts feed, no KDS-board widget) | #12, this PR |
| INV-07 | R2 | Transfers | Done (API and screens) | #12, this PR |
| INV-08 | R2 | Suggested purchase orders (ATLAS) | Done (API and approve in alerts feed) | #12, this PR |
| STF-07 | R2 | Assisted scheduling (VANGUARD) | Done (API and draft schedule review) | #12, this PR |
| FIN-04 | R2 | Food cost | Done (API and screens) | #12, this PR |
| FIN-05 | R2 | P&L lite | Done (API and screens, org P&L) | #12, this PR |
| AI-ASSIST-01 | R2 | ORION Assistant | Done (API and chat screen, SSE with JSON fallback) | #12, this PR |
| AI-ATLAS | R2 | Demand & inventory | Done (API and forecast/orders/prep screens) | #12, this PR |
| AI-NEXUS | R2 | Kitchen orchestration | Done (API; alerts feed, no board widget) | #12, this PR |
| AI-HOST | R2 | FOH intelligence | Done (API and host UI hooks) | #12, this PR |
| AI-VANGUARD | R2 | Workforce | Done (API and screens) | #12, this PR |
| AI-VAULT | R2 | Money & loss | Done (API and screen) | #11, this PR |
| INT-05 | R2 | Weather API (Open-Meteo) | Done (Open-Meteo + fake adapter) | #12 |
| INT-06 | R2 | Anthropic Claude API | Done (Anthropic adapter + fake) | #12 |
| MNU-06 | R3 | Menu engineering (SAGE) | Done (backend: menu matrix, price suggestions, margin erosion, description drafts; screens done) | this PR |
| POS-11 | R1 | Customer display | Done (API: display feed and present; `display` device kind; `/display` screen; POS mirrors counter orders; paired per location, not per terminal) | this PR |
| POS-10 | R3 | Upsell suggestions | Done (backend: selector, endpoints, switch, acceptance event; POS UI done) | this PR |
| FOH-05 | R3 | Online booking widget | Done (backend: public availability, booking, signed manage links, deposit holds; widget done) | this PR |
| FOH-06 | R3 | QR table ordering & pay | Done (backend: signed table QR, public menu, guest orders, pay, split, receipt; page done) | this PR |
| GST-02 | R3 | Guest DNA | Done (backend: Guest DNA on read; UI done) | this PR |
| GST-03 | R3 | Loyalty | Done (backend: loyalty ledger, tiers, rewards, redemption; UI done) | this PR |
| GST-04 | R3 | Campaigns | Done (backend: segments, campaigns, consent, quiet hours, STOP; UI done; no birthday trigger) | this PR |
| GST-05 | R3 | Feedback | Done (backend: survey, ratings, low-score alert; public pages done) | this PR |
| AI-SAGE | R3 | Menu & pricing | Done (backend; screens next) | this PR |
| AI-PULSE | R3 | Guests | Done (backend: churn, win-back drafts, sentiment; UI done) | this PR |
| FIN-06 | R4 | In-house accounting (QuickBooks/Xero sync is now an optional export) | Backend done: chart of accounts, balanced append-only journal, auto-posting of closed days and expenses, manual entries, reversal, period locks, trial balance / P&L / balance sheet / general ledger with CSV (`accounting/ledger/*`). Sync backend and its desk screens kept. Desk screens for the ledger not built yet | this PR |
| INT-07 | R4 | Uber Eats / DoorDash | Done (backend: signed webhook, mapping, delivery checks, status updates; live adapters untested; desk screens: delivery stores, menu mapping, delivery order accept and reject list, failure queue) | this PR |
| INT-08 | R4 | QuickBooks Online / Xero | Done (backend: QuickBooks and Xero adapters with fakes; live untested) | this PR |
| INT-09 | R4 | Google Reserve | Done (backend: availability, booking, feed, signed requests; live feed upload not built; desk screen: bookable-time settings, connection, Google bookings) | this PR |
| INT-10 | R4 | Public REST API + webhooks | Done (backend: API keys, scoped read API, signed webhooks; desk screens: API keys, webhook endpoints, delivery log) | this PR |

## Journeys (Playwright)

| Journey | Status |
|---|---|
| R0 foundation: GM registers a POS tablet, server signs in with PIN (`e2e/r0-foundation.spec.ts`) | In review |
| J-01 Dine-in service | Done (Playwright, server side) |
| J-02 Counter / quick service (`e2e/pos.spec.ts`: cashier PIN, counter order, cash into the open drawer, close sends the items to the KDS with the order number, bump; the no-drawer warning is its own test) | Done (Playwright, now with the customer display and the expo "call the number" screen in the same journey) |
| J-03 Void, comp and discount with approval | Done (Playwright) |
| J-04 Opening and closing a shift | Done (Playwright) |
| J-05 Reservation to seating | Done (Playwright) |
| J-06 Walk-in waitlist | Done (Playwright) |
| J-07 Receiving and counting stock | Done (Playwright) |
| J-08 Building the weekly schedule | Done (Playwright) |
| J-09 Clocking in and out | Done (Playwright) |
| J-10 Morning briefing with intelligence (`e2e/j10-morning-briefing.spec.ts`: alerts with reasons and approve/snooze/dismiss, draft week, Vault, forecast by hour, prep list) | Done (Playwright). The Today dashboard itself has no intelligence cards; the briefing is the Alerts feed plus Forecast |
| J-11 Asking the ORION Assistant (`e2e/assistant.spec.ts`: ask, data chip and answer; then the assistant drafts a shift, the manager approves it and the staff service creates it as the approver, with the audit trail and recommendation state asserted; a dismissed draft changes nothing) | Done (Playwright) |
| J-12 Guest books online and orders at the table (`e2e/r3-guest.spec.ts`: one run from the online booking, host check-in and seating, QR order, server confirm, KDS ticket, guest pays a share and the rest, loyalty points on the booking's guest, booking completed; FOH-05 and FOH-06 keep their own specs) | Done (Playwright). The journey plays the card gateway (signed webhook) and the background worker, see decisions log |
| J-13 Menu engineering review (`e2e/r3-guest-experience.spec.ts`) | Done (Playwright) |
| R4 integrations desk: API keys and webhooks, accounting and reconciliation, delivery mapping and failure queue, Google Reserve (`e2e/r4-integrations.spec.ts`) | Done (Playwright) |
