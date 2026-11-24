# ORION build progress

Tracks every PRD feature ID (CLAUDE.md §4). Status: Not started · In progress · In review · Done.
Update this file in the same PR as the work.

## R0 — Foundation

| Item | Status | PR |
|---|---|---|
| Monorepo layout (Architecture §3), docs in `docs/` | Done | #1 |
| Docker Compose stack: Postgres, Redis, Mailpit, backend, worker, beat, frontend | Done (CI builds the images; runs in Codespaces via `make up-codespaces`) | #1 |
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
| PLT-05 | R1 | Audit log | Done (API and screens) | merged (PR number not recorded), merged (PR number not recorded) |
| PLT-06 | R1 | Notifications | Done (API and screens) | #3, merged (PR number not recorded) |
| MNU-01 | R1 | Menu structure | Done (API and screens) | #2, merged (PR number not recorded) |
| MNU-02 | R1 | Items | Done (API and screens) | #2, merged (PR number not recorded) |
| MNU-03 | R1 | Modifiers | Done (API and screens) | #2, merged (PR number not recorded) |
| MNU-04 | R1 | Recipes | Done (API and screens) | #3, merged (PR number not recorded) |
| MNU-05 | R1 | 86 list | Done (API and screens) | #2, merged (PR number not recorded) |
| POS-01 | R1 | Order entry | Done (API and screens) | #5, merged (PR number not recorded) |
| POS-02 | R1 | Tables and checks | Done (API and screens) | #5, merged (PR number not recorded) |
| POS-03 | R1 | Course firing | Done (API and screens) | #5, merged (PR number not recorded) |
| POS-04 | R1 | Payments | Done (API and screens) | #6, #12, merged (PR number not recorded) |
| POS-05 | R1 | Discounts, voids, comps | Done (API and screens) | #5, merged (PR number not recorded) |
| POS-06 | R1 | Taxes and service charges | Done (API and screens) | #2, #5, merged (PR number not recorded) |
| POS-07 | R1 | Receipts | Done (API and screens) | #6, merged (PR number not recorded) |
| POS-08 | R1 | Cash management | Done (API and screens) | #6, merged (PR number not recorded) |
| POS-09 | R1 | Offline resilience | Done (API and screens) | merged (PR number not recorded) |
| KDS-01 | R1 | Station routing | Done (API and screens) | #7, merged (PR number not recorded) |
| KDS-02 | R1 | Live tickets | Done (API and screens) | #7, merged (PR number not recorded) |
| KDS-03 | R1 | Ticket aging | Done (API and screens) | #7, merged (PR number not recorded) |
| KDS-04 | R1 | Allergy acknowledgement | Done (API and screens) | #7, merged (PR number not recorded) |
| KDS-05 | R1 | Bump, recall, all-day view | Done (API and screens) | #7, merged (PR number not recorded) |
| KDS-08 | R1 | Counter order call-out (expo) | Done (API: counter-orders list and collect; screens: Counter orders tab on the expo station and `/kds/call`; no audible chime) | merged (PR number not recorded) |
| KDS-06 | R1 | Prep list & waste log | Done (API and screens) | #3, merged (PR number not recorded) |
| FOH-01 | R1 | Floor plan editor | Done (API and screens) | #4, merged (PR number not recorded) |
| FOH-02 | R1 | Live floor map | Done (API and screens) | #4, merged (PR number not recorded) |
| FOH-03 | R1 | Reservations | Done (API and screens) | #4, merged (PR number not recorded) |
| FOH-04 | R1 | Waitlist | Done (API and screens) | #4, merged (PR number not recorded) |
| INV-01 | R1 | Ingredients | Done (API and screens) | #3, merged (PR number not recorded) |
| INV-02 | R1 | Stock ledger | Done (API and screens) | #3, merged (PR number not recorded) |
| INV-03 | R1 | Real-time depletion | Done (API and screens) | #3, merged (PR number not recorded) |
| INV-04 | R1 | Suppliers & purchase orders | Done (API and screens) | #3, merged (PR number not recorded) |
| INV-05 | R1 | Stock counts | Done (API and screens) | #3, merged (PR number not recorded) |
| INV-06 | R1 | Prep production | Done (API and screens) | #3, merged (PR number not recorded) |
| STF-01 | R1 | Employees | Done (API and screens) | #8, merged (PR number not recorded) |
| STF-02 | R1 | Availability & time off | Done (API and screens) | #8, merged (PR number not recorded) |
| STF-03 | R1 | Schedule builder | Done (API and screens) | #8, merged (PR number not recorded) |
| STF-04 | R1 | Shift swaps & open shifts | Done (API and screens) | #8, merged (PR number not recorded) |
| STF-05 | R1 | Time clock | Done (API and screens) | #8, merged (PR number not recorded) |
| STF-06 | R1 | Timesheets & tips | Done (API and screens) | #8, merged (PR number not recorded), merged (PR number not recorded) |
| GST-01 | R1 | Guest records | Done (API and screens) | #4, merged (PR number not recorded) |
| GST-06 | R1 | Privacy | Done (API and screens) | #4, merged (PR number not recorded) |
| FIN-01 | R1 | End-of-day report | Done (API and screens) | merged (PR number not recorded), merged (PR number not recorded) |
| FIN-02 | R1 | Live dashboard | Done (API and screens) | merged (PR number not recorded), merged (PR number not recorded) |
| FIN-03 | R1 | Report exports | Done (API and screens) | merged (PR number not recorded), merged (PR number not recorded) |
| INT-01 | R1 | Stripe (Terminal + Payment Element + webhooks) | Done (Stripe adapter + fake; Terminal and Payment Element flows; live keys not used) | #6, #13 |
| INT-02 | R1 | Email provider (SendGrid or SMTP) | Done (email adapter + fake) | #3 |
| INT-03 | R1 | Twilio | Done (Twilio adapter + fake, inbound STOP/START) | #3 |
| INT-04 | R1 | ESC/POS printers via print bridge | Done (backend: printers, bridge tokens, receipt and kitchen chit jobs rendered to ESC/POS, pull queue with leases and retries; bridge client and protocol in `docs/print-bridge.md`; fake printer for tests; desk Settings > Printers and Print queue screens, Print receipt on the closed check and Print chit on KDS tickets through the offline outbox; no automatic chit when a KDS screen goes offline; browser-to-printer drivers in `frontend/src/lib/print`: Epson ePOS and Star WebPRNT over the LAN with a fake driver, per-printer `driver`/`host`/`use_https`, browser claim/report endpoints, automatic fallback to the bridge queue; Epson and Star wire formats not yet verified on real hardware) | merged (PR number not recorded), merged (PR number not recorded) |
| PLT-07 | R2 | Alerts feed | Done (API and screens) | #11, merged (PR number not recorded) |
| KDS-07 | R2 | Kitchen pacing (NEXUS) | Done (API; pacing alerts in the alerts feed, no KDS-board widget) | #12, merged (PR number not recorded) |
| INV-07 | R2 | Transfers | Done (API and screens) | #12, merged (PR number not recorded) |
| INV-08 | R2 | Suggested purchase orders (ATLAS) | Done (API and approve in alerts feed) | #12, merged (PR number not recorded) |
| STF-07 | R2 | Assisted scheduling (VANGUARD) | Done (API and draft schedule review) | #12, merged (PR number not recorded) |
| FIN-04 | R2 | Food cost | Done (API and screens) | #12, merged (PR number not recorded) |
| FIN-05 | R2 | P&L lite | Done (API and screens, org P&L) | #12, merged (PR number not recorded) |
| AI-ASSIST-01 | R2 | ORION Assistant | Done (API and chat screen, SSE with JSON fallback) | #12, merged (PR number not recorded) |
| AI-ATLAS | R2 | Demand & inventory | Done (API and forecast/orders/prep screens) | #12, merged (PR number not recorded) |
| AI-NEXUS | R2 | Kitchen orchestration | Done (API; alerts feed, no board widget) | #12, merged (PR number not recorded) |
| AI-HOST | R2 | FOH intelligence | Done (API and host UI hooks) | #12, merged (PR number not recorded) |
| AI-VANGUARD | R2 | Workforce | Done (API and screens) | #12, merged (PR number not recorded) |
| AI-VAULT | R2 | Money & loss | Done (API and screen) | #11, merged (PR number not recorded) |
| INT-05 | R2 | Weather API (Open-Meteo) | Done (Open-Meteo + fake adapter) | #12 |
| INT-06 | R2 | Anthropic Claude API | Done (Anthropic adapter + fake) | #12 |
| MNU-06 | R3 | Menu engineering (SAGE) | Done (backend: menu matrix, price suggestions, margin erosion, description drafts; screens done) | merged (PR number not recorded) |
| POS-11 | R1 | Customer display | Done (API: display feed and present; `display` device kind; `/display` screen; POS mirrors counter orders; paired per location, not per terminal) | merged (PR number not recorded) |
| POS-10 | R3 | Upsell suggestions | Done (backend: selector, endpoints, switch, acceptance event; POS UI done) | merged (PR number not recorded) |
| FOH-05 | R3 | Online booking widget | Done (backend: public availability, booking, signed manage links, deposit holds; widget done) | merged (PR number not recorded) |
| FOH-06 | R3 | QR table ordering & pay | Done (backend: signed table QR, public menu, guest orders, pay, split, receipt; page done) | merged (PR number not recorded) |
| GST-02 | R3 | Guest DNA | Done (backend: Guest DNA on read; UI done) | merged (PR number not recorded) |
| GST-03 | R3 | Loyalty | Done (backend: loyalty ledger, tiers, rewards, redemption; UI done) | merged (PR number not recorded) |
| GST-04 | R3 | Campaigns | Done (backend: segments, campaigns, consent, quiet hours, STOP; UI done; no birthday trigger) | merged (PR number not recorded) |
| GST-05 | R3 | Feedback | Done (backend: survey, ratings, low-score alert; public pages done) | merged (PR number not recorded) |
| AI-SAGE | R3 | Menu & pricing | Done (backend and screens) | merged (PR number not recorded) |
| AI-PULSE | R3 | Guests | Done (backend: churn, win-back drafts, sentiment; UI done) | merged (PR number not recorded) |
| FIN-06 | R4 | In-house accounting (QuickBooks/Xero sync is now an optional export) | Done: chart of accounts, balanced append-only journal, auto-posting of closed days and expenses, manual entries, reversal, period locks, trial balance / P&L / balance sheet / general ledger with CSV (`accounting/ledger/*`). Sync backend and its desk screens kept. Desk screens built (`/m/<location>/accounting`: overview, chart, journal, reports; `e2e/accounting.spec.ts`) | merged (PR number not recorded) |
| INT-07 | R4 | Uber Eats / DoorDash | Done (backend: signed webhook, mapping, delivery checks, status updates; live adapters untested; desk screens: delivery stores, menu mapping, delivery order accept and reject list, failure queue) | merged (PR number not recorded) |
| INT-08 | R4 | QuickBooks Online / Xero | Done (backend: QuickBooks and Xero adapters with fakes; live untested) | merged (PR number not recorded) |
| INT-09 | R4 | Google Reserve | Done (backend: availability, booking, feed, signed requests; live feed upload not built; desk screen: bookable-time settings, connection, Google bookings) | merged (PR number not recorded) |
| INT-10 | R4 | Public REST API + webhooks | Done (backend: API keys, scoped read API, signed webhooks; desk screens: API keys, webhook endpoints, delivery log) | merged (PR number not recorded) |

## Known gaps (audit of 2026-11-08, `/mnt/project-files/orion-docs/feature-audit-2026-11-08.md`)

Features above are marked Done for their built scope; these acceptance-criteria gaps remain and are open work, not done.

| Gap | Feature | Status |
|---|---|---|
| Gift-card tender (split by seat, evenly, by item and custom amounts already work at the POS; loyalty points are redeemed as a reward discount) | POS-04 | Not started |
| 30-minute offline soak test (AC says zero loss or duplicates) | POS-09 | Not started |
| Timing checks: KDS under 1 s p95, menu and customer display under 2 s | KDS-02, MNU-05, POS-11 | Not started |
| Station-load display on the KDS board | KDS-07, AI-NEXUS | Not started |
| Automatic kitchen chit when no KDS screen is online: done (`printing/handlers.py`, tests `TestOfflineKitchenFallback`); printer formats still unverified on hardware | POS-07, INT-04 | Partly done |
| Birthday campaign trigger | GST-04 | Not started |
| Live Google Reserve feed upload; live delivery and accounting adapters untested | INT-09, INT-07, INT-08 | Not started |
| Cross-tenant tests for org-level endpoints | PLT-01 | Done (`tests/test_tenant_isolation_org.py`: org overview, org P&L, notifications) |
| R4 scope with no feature ID: HQ dashboard, brand-level settings, i18n beyond `en`, custom roles (PLT-03) | R4 | Untracked; the R4 gate is undefined |
| Nepal: Sunday week start, Nepali UI, Bikram Sambat, eSewa/Khalti/fonepay, Nepal holiday calendar for ATLAS (US only today) | Localisation | Needs owner decision |

## Journeys (Playwright)

| Journey | Status |
|---|---|
| R0 foundation: GM registers a POS tablet, server signs in with PIN (`e2e/r0-foundation.spec.ts`) | Done (Playwright) |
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
