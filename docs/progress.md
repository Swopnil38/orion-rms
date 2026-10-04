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
| INT-01 | R1 | Stripe (Terminal + Payment Element + webhooks) | Not started |  |
| INT-02 | R1 | Email provider (SendGrid or SMTP) | Not started |  |
| INT-03 | R1 | Twilio | Not started |  |
| INT-04 | R1 | ESC/POS printers via print bridge | Not started |  |
| PLT-07 | R2 | Alerts feed | In progress (backend API done; screen next) | #11 |
| KDS-07 | R2 | Kitchen pacing (NEXUS) | Done (backend: cook times, station load, pacing, late-ticket alerts; no screen yet) | #12 |
| INV-07 | R2 | Transfers | Done (backend; no screen yet) | #12 |
| INV-08 | R2 | Suggested purchase orders (ATLAS) | Done (backend; approve in alerts feed) | #12 |
| STF-07 | R2 | Assisted scheduling (VANGUARD) | Done (backend: draft schedule, understaffed warning; no screen yet) | #12 |
| FIN-04 | R2 | Food cost | Done (backend + CSV; no screen yet) | #12 |
| FIN-05 | R2 | P&L lite | Done (backend: expenses, P&L, org roll-up; no screen yet) | #12 |
| AI-ASSIST-01 | R2 | ORION Assistant | Done (backend: tools, drafts only, logging, budget, SSE; chat screen next) | #12 |
| AI-ATLAS | R2 | Demand & inventory | Done (backend: forecast, prep list, suggested POs) | #12 |
| AI-NEXUS | R2 | Kitchen orchestration | Done (backend) | #12 |
| AI-HOST | R2 | FOH intelligence | Done (backend: table suggestion, turn times, waitlist ETA, no-show risk) | #12 |
| AI-VANGUARD | R2 | Workforce | Done (backend) | #12 |
| AI-VAULT | R2 | Money & loss | In progress (v1 rules + daily reconciliation done; screen next) | #11 |
| INT-05 | R2 | Weather API (Open-Meteo) | Done (Open-Meteo + fake adapter) | #12 |
| INT-06 | R2 | Anthropic Claude API | Done (Anthropic adapter + fake) | #12 |
| MNU-06 | R3 | Menu engineering (SAGE) | Not started |  |
| POS-10 | R3 | Upsell suggestions | Not started |  |
| FOH-05 | R3 | Online booking widget | Not started |  |
| FOH-06 | R3 | QR table ordering & pay | Not started |  |
| GST-02 | R3 | Guest DNA | Not started |  |
| GST-03 | R3 | Loyalty | Not started |  |
| GST-04 | R3 | Campaigns | Not started |  |
| GST-05 | R3 | Feedback | Not started |  |
| AI-SAGE | R3 | Menu & pricing | Not started |  |
| AI-PULSE | R3 | Guests | Not started |  |
| FIN-06 | R4 | Accounting sync | Not started |  |
| INT-07 | R4 | Uber Eats / DoorDash | Not started |  |
| INT-08 | R4 | QuickBooks Online / Xero | Not started |  |
| INT-09 | R4 | Google Reserve | Not started |  |
| INT-10 | R4 | Public REST API + webhooks | Not started |  |

## Journeys (Playwright)

| Journey | Status |
|---|---|
| R0 foundation: GM registers a POS tablet, server signs in with PIN (`e2e/r0-foundation.spec.ts`) | In review |
| J-01 Dine-in service | Done (Playwright, server side) |
| J-02 Counter / quick service | Not started |
| J-03 Void, comp and discount with approval | Done (Playwright) |
| J-04 Opening and closing a shift | Done (Playwright) |
| J-05 Reservation to seating | Done (Playwright) |
| J-06 Walk-in waitlist | Done (Playwright) |
| J-07 Receiving and counting stock | Done (Playwright) |
| J-08 Building the weekly schedule | Done (Playwright) |
| J-09 Clocking in and out | Done (Playwright) |
| J-10 Morning briefing with intelligence | Not started |
| J-11 Asking the ORION Assistant | Not started |
| J-12 Guest books online and orders at the table | Not started |
| J-13 Menu engineering review | Not started |
