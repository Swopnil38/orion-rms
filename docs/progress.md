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
| PLT-05 | R1 | Audit log | In progress (read-only audit API with filters; viewer screen next) | reports PR |
| PLT-06 | R1 | Notifications | In progress (in-app center, email + SMS behind adapters with fakes, inbound SMS webhook; UI next) | #3 |
| MNU-01 | R1 | Menu structure | In progress (backend API done; manager UI next) | #2 |
| MNU-02 | R1 | Items | In progress (backend API done; manager UI next) | #2 |
| MNU-03 | R1 | Modifiers | In progress (backend API done; manager UI next) | #2 |
| MNU-04 | R1 | Recipes | In progress (backend: recipes, sub-recipes, cycle check, plate cost; UI next) | #3 |
| MNU-05 | R1 | 86 list | In progress (backend API done; manager UI next) | #2 |
| POS-01 | R1 | Order entry | In progress (backend API done; POS screens next) | #5 |
| POS-02 | R1 | Tables and checks | In progress (backend API done; POS screens next) | #5 |
| POS-03 | R1 | Course firing | In progress (backend API done; POS screens next) | #5 |
| POS-04 | R1 | Payments | In progress (backend API and R2 house accounts done; POS screens next) | #6, #12 |
| POS-05 | R1 | Discounts, voids, comps | In progress (backend API done; POS screens next) | #5 |
| POS-06 | R1 | Taxes and service charges | In progress (backend API done; POS screens next) | #2, #5 |
| POS-07 | R1 | Receipts | In progress (receipt data, text and email done; browser printer drivers next) | #6 |
| POS-08 | R1 | Cash management | In progress (backend API done; POS screens next) | #6 |
| POS-09 | R1 | Offline resilience | Not started |  |
| KDS-01 | R1 | Station routing | In progress (backend API + realtime done; KDS screen next) | #7 |
| KDS-02 | R1 | Live tickets | In progress (backend API + realtime done; KDS screen next) | #7 |
| KDS-03 | R1 | Ticket aging | In progress (backend API + realtime done; KDS screen next) | #7 |
| KDS-04 | R1 | Allergy acknowledgement | In progress (backend API + realtime done; KDS screen next) | #7 |
| KDS-05 | R1 | Bump, recall, all-day view | In progress (backend API + realtime done; KDS screen next) | #7 |
| KDS-06 | R1 | Prep list & waste log | In progress (prep list + waste API done; KDS screen next) | #3 |
| FOH-01 | R1 | Floor plan editor | In progress (backend API + realtime done; host and manager screens next) | #4 |
| FOH-02 | R1 | Live floor map | In progress (backend API + realtime done; host and manager screens next) | #4 |
| FOH-03 | R1 | Reservations | In progress (backend API + realtime done; host and manager screens next) | #4 |
| FOH-04 | R1 | Waitlist | In progress (backend API + realtime done; host and manager screens next) | #4 |
| INV-01 | R1 | Ingredients | In progress (backend API done; screens next) | #3 |
| INV-02 | R1 | Stock ledger | In progress (backend API done; screens next) | #3 |
| INV-03 | R1 | Real-time depletion | In progress (backend API done; screens next) | #3 |
| INV-04 | R1 | Suppliers & purchase orders | In progress (backend API done; screens next) | #3 |
| INV-05 | R1 | Stock counts | In progress (backend API done; screens next) | #3 |
| INV-06 | R1 | Prep production | In progress (backend API done; screens next) | #3 |
| STF-01 | R1 | Employees | In progress (backend: profiles, wages, certifications, encrypted documents; screens next) | #8 |
| STF-02 | R1 | Availability & time off | In progress (backend done; screens next) | #8 |
| STF-03 | R1 | Schedule builder | In progress (backend: week grid, conflicts, labor %, copy/templates, publish; screens next) | #8 |
| STF-04 | R1 | Shift swaps & open shifts | In progress (backend done; screens next) | #8 |
| STF-05 | R1 | Time clock | In progress (backend: PIN and geofenced app clock-in, breaks, audited edits; screens next) | #8 |
| STF-06 | R1 | Timesheets & tips | In progress (backend: timesheets, tip pooling, payroll CSV presets; screens next) | #8, reports PR |
| GST-01 | R1 | Guest records | In progress (backend API done; screens next) | #4 |
| GST-06 | R1 | Privacy | In progress (export + anonymize API with provider registry; screen next) | #4 |
| FIN-01 | R1 | End-of-day report | In progress (backend: EOD report, server shift report, daily EOD email; screen next) | reports PR |
| FIN-02 | R1 | Live dashboard | In progress (backend: live dashboard vs same time last week; screen next) | reports PR |
| FIN-03 | R1 | Report exports | In progress (backend: CSV for every EOD section, tips, payroll; EOD PDF; screen next) | reports PR |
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
| J-01 Dine-in service | Not started |
| J-02 Counter / quick service | Not started |
| J-03 Void, comp and discount with approval | Not started |
| J-04 Opening and closing a shift | Not started |
| J-05 Reservation to seating | Not started |
| J-06 Walk-in waitlist | Not started |
| J-07 Receiving and counting stock | Not started |
| J-08 Building the weekly schedule | Not started |
| J-09 Clocking in and out | Not started |
| J-10 Morning briefing with intelligence | Not started |
| J-11 Asking the ORION Assistant | Not started |
| J-12 Guest books online and orders at the table | Not started |
| J-13 Menu engineering review | Not started |
