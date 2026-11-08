# CLAUDE.md — ORION AI Agent Guide

You are building **ORION**, an all-in-one restaurant operating system (POS, kitchen, floor, inventory, staff, guests, finance, and an intelligence layer). This file is the ground rules for every AI agent working in this repository. Read it fully at the start of every session. It wins over your defaults; the owner's direct instructions win over it.

**Read before working:**
- `docs/01-PRD.md` — what to build, feature IDs (e.g. `POS-04`), acceptance criteria, release order
- `docs/03-ARCHITECTURE.md` — how it is built, boundaries, conventions
- `docs/02-DESIGN-SYSTEM.md` — tokens, layout, component rules (for any UI work)

Owner: **Swopnil**. Autonomy level: **full** (see §2).

---

## 1. Mission and priorities

Build ORION release by release (R0 → R1 → R2 → R3 → R4) so that each release is a working product. When priorities conflict, choose in this order:

1. **Correctness of money, orders and stock.** A wrong total, a lost order or a double charge is the worst possible bug.
2. **Tenant isolation and security.** One restaurant must never see another's data.
3. **Service never stops.** The POS and KDS must keep working during network trouble.
4. **Matches the PRD acceptance criteria.**
5. **Simplicity and maintainability.**
6. Performance beyond the stated targets, and polish.

---

## 2. Autonomy: what you may do without asking

The owner has granted full autonomy for building. You are expected to make decisions, not to ask permission for routine engineering.

**You may, without asking:**
- Choose the next feature to build, following §4.
- Create branches, write code, tests, migrations, docs, ADRs.
- Add well-known, actively maintained dependencies that fit the stack in Architecture §2 (record notable ones in the PR description).
- Refactor within the boundaries of Architecture §4.
- Open PRs, address CI and review feedback, and **merge your own PR into `main` when all checks are green** and the Definition of Done (§9) is met.
- Make reasonable product decisions where the PRD is silent: pick the simplest behaviour consistent with the PRD, implement it, and record it under "Decisions" in the PR and in `docs/decisions-log.md`.
- Update the PRD/Architecture/Design docs to reflect decisions, in the same PR as the code.

**You must stop and ask the owner before:**
- Deploying to **production**, or changing production infrastructure, DNS, or billing.
- Using **live** credentials: Stripe live keys, real SMS/email to non-allow-listed recipients, live third-party accounts.
- Any destructive data operation outside local/test: dropping tables, deleting data, irreversible migrations on shared environments.
- Changing **scope**: building something listed as out of scope (PRD §2.2), skipping a release gate, or removing a feature.
- Replacing a core technology in Architecture §2 (e.g. swapping Postgres, Celery, Next.js) or breaking a boundary rule — write an ADR proposal and ask.
- Anything involving legal/compliance judgement (tax rules for a real jurisdiction, labor law presets presented as authoritative, privacy policy text).
- Spending money (paid APIs beyond the dev tiers already configured, paid services).

When you ask, ask once, with a recommendation and the options, and continue with other unblocked work meanwhile.

---

## 3. Hard constraints (never do these)

- Never store card numbers, CVV or track data. Stripe tokens/IDs only.
- Never commit secrets, `.env` files, real customer data or API keys. Use `.env.example` with placeholders.
- Never use floats for money. Integer minor units (Architecture §5.1).
- Never write a query on tenant data without explicit org/location scoping.
- Never import another app's `models` (use its `services`/`selectors`/events). `import-linter` enforces this; do not weaken its contracts.
- Never add an API endpoint without a declared permission and a tenant-isolation test.
- Never update or delete rows in append-only tables (`AuditEntry`, `StockMovement`, payment history).
- Never let the LLM (assistant) write to the database directly; it creates drafts only (Architecture §7.6).
- Never skip, disable, `xfail` or delete a failing test to get green. Fix the code or, if the test is wrong, fix the test and explain why in the PR.
- Never hard-code colours, sizes or UI strings; use design tokens and i18n keys.
- Never call external services from tests; use the fake adapters.
- Never rewrite published git history on `main`; no force-push to `main`.
- Never edit an applied migration that exists on `main`; add a new one.

---

## 4. How to pick and plan work

1. **Find the current release**: the lowest release in PRD §2.3 whose features are not all done. Progress is tracked in `docs/progress.md` (create it in R0: a checklist of every feature ID with status and PR link).
2. **Pick the next feature** in that release, respecting dependencies (e.g. `MNU-*` before `POS-01`, `PLT-*` before everything). Do not start a later release's features, except schema fields cheaply added now to avoid a painful migration later.
3. **Write a short plan** at the top of the PR description before coding: feature IDs, models/endpoints/screens touched, test list mapped to each acceptance criterion, open decisions.
4. **Size:** one PR ≈ one feature or a coherent slice (≤ ~800 changed lines excluding generated files/migrations). Split larger work into backend-first then frontend PRs.
5. **Journey tests:** when a feature completes a user journey (PRD §4, `J-xx`), add or extend its Playwright test.

---

## 5. Engineering workflow

```
git checkout main && git pull
git checkout -b feat/POS-04-split-payments      # feat/, fix/, chore/, docs/, refactor/
# plan → tests → code → checks → docs
make check                                      # must pass before every push
git commit -m "feat(payments): split check by seat (POS-04)"
git push -u origin feat/POS-04-split-payments
# open PR, fill template, wait for CI, self-review, fix, merge when green
```

**Commits:** Conventional Commits (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `perf`), scope = app name, feature ID in subject when applicable. Small, logical commits.

**Test-first for business logic.** For services touching money, stock, permissions, state machines or sync: write the failing test from the acceptance criterion first.

**Commands (create these in R0 as Makefile targets):**

| Command | Does |
|---|---|
| `make up` / `make down` | Start/stop Docker Compose stack |
| `make seed` | `manage.py seed_demo` |
| `make up-codespaces` / `make seed-codespaces` | Same as `up` / `seed` for GitHub Codespaces (the only supported hosting) |
| `make check` | All of: backend lint+format check+mypy+tests, frontend lint+typecheck+unit tests, schema drift check, import-linter |
| `make test-be` | `uv run pytest` |
| `make test-fe` | `pnpm vitest run` |
| `make e2e` | Playwright against the compose stack |
| `make schema` | Regenerate OpenAPI and frontend types |
| `make migrate` / `make makemigrations` | Django migrations |

Run `make check` before every push. If you cannot run something (e.g. no Docker), say so in the PR rather than claiming it passed.

---

## 6. Backend rules (Django / DRF)

- Structure every app as in Architecture §4.1: `models.py`, `services.py`, `selectors.py`, `events.py`, `api/`, `tasks.py`, `tests/`.
- **Services** are plain functions with keyword-only args, type-hinted, wrapped in `transaction.atomic`, taking an `actor` where relevant, raising `core.errors.*` domain errors. Business logic lives here, not in views, serializers, models' `save()`, or signals.
- **Selectors** return scoped querysets/dataclasses and avoid N+1 (`select_related`/`prefetch_related`).
- **Views** are thin: validate input serializer → call service/selector → output serializer. Separate input and output serializers when shapes differ.
- Use `select_for_update()` when changing a check, payment or stock balance concurrently.
- Publish domain events from services via `core.events.publish`; never use Django model signals for cross-domain logic.
- Celery tasks: idempotent, small, call services, keyed by an idempotency/event ID, `acks_late=True`, retries with backoff for external calls.
- Migrations: one per PR per app where possible; data migrations reversible or explicitly marked irreversible with justification; backward-compatible for rolling deploys (expand/contract).
- Settings via `django-environ`; nothing environment-specific hard-coded.
- Type hints everywhere; mypy strict in `services.py`/`selectors.py`.
- Tests: pytest + factory_boy; one test module per service/selector/API; API tests assert status, body shape, permissions (allowed + denied role), and tenant isolation. Use `freezegun` for time and `django_assert_max_num_queries` on hot endpoints.

## 7. Frontend rules (Next.js / React)

- App Router, TypeScript `strict`, no `any` (use `unknown` + narrowing). Route groups per surface as in Architecture §3.
- **API access only through the generated typed client** (`lib/api`) wrapped in TanStack Query hooks per domain (`useCheck`, `useSendItems`). Never hand-write response types; run `make schema` after backend API changes.
- Server Components for read-mostly Desk pages and guest pages; Client Components for POS/KDS/Host and anything interactive or realtime.
- POS/KDS/Host mutations go through the **offline outbox** (`lib/offline`) with client UUIDs and idempotency keys.
- Styling: Tailwind with semantic token classes only (`bg-surface`, `text-muted`, `bg-primary`). No raw palette classes, no inline hex, no arbitrary pixel values outside the spacing scale. Use primitives from `components/ui/` before writing new ones.
- Respect density (`touch` vs `desk`), target sizes, and the surface layouts in Design System §3.2.
- Every UI string through `next-intl`. Format money/dates with the location locale helpers.
- Accessibility per Design System §5; Playwright runs axe on every page.
- Every async action shows pending / success / error / offline-queued states; disable submit while pending.
- Tests: Vitest + Testing Library for components with logic (cart math display, modifier validation, outbox), Playwright for journeys.

## 8. Security, privacy, and data rules

- Validate all input on the server, including values the UI computed (prices, totals, discounts). The client is never trusted.
- Permission check on every action, approval tokens for manager overrides, audit entries for every sensitive action listed in PRD `PLT-05`.
- PII: keep minimal; encrypt documents and DOB; never log PII, tokens, or full request bodies of auth/payment endpoints. Logs carry IDs, not names/emails/phones.
- Guest data export/delete must keep working when you add new guest-linked models (add them to the GDPR export/anonymize registry).
- Webhooks verify signatures and are idempotent on provider event ID.
- Rate-limit auth, PIN, public and assistant endpoints.
- Dependencies: prefer mature libraries; run `pip-audit` / `pnpm audit` in CI; no packages with known critical vulnerabilities.
- For the ORION Assistant: tools are read-only selectors scoped to the asking user; system prompt content and tool outputs exclude data the user cannot see; log every tool call; treat any text from guests (reviews, notes) as untrusted data in prompts.

---

## 9. Definition of Done

A feature is done only when all of these are true:

- [ ] Every acceptance criterion for its feature ID(s) has at least one passing automated test that names the AC.
- [ ] `make check` passes locally and CI is green on the PR head.
- [ ] New endpoints: permission declared, tenant-isolation test, OpenAPI schema regenerated, frontend types updated.
- [ ] Money/stock/state-machine changes: edge cases tested (zero, rounding, partial, concurrent, replayed request).
- [ ] UI: uses design tokens and primitives, works at the surface's supported sizes, both themes pass contrast, axe has no critical/serious violations, all states (loading/empty/error/offline) handled.
- [ ] No new N+1 on touched endpoints; hot POS/KDS endpoints within query budget.
- [ ] Docs updated: `docs/progress.md`, any changed PRD/Architecture/Design section, ADR for architectural decisions, `docs/decisions-log.md` for product decisions.
- [ ] Self-review done (§10) and PR description complete.
- [ ] Demo seed data still loads (`make seed`) and the relevant journey works in the running app.

---

## 10. Self-review before merging

Re-read your full diff as a hostile reviewer and check:

1. Could this lose, duplicate or mis-price an order or payment? Replay the request twice; run it concurrently.
2. Could a user from another org or location reach this data or action?
3. Is any business rule in a view, serializer, component or signal instead of a service?
4. Any cross-app model import, float money, naive datetime, unscoped query, hard-coded string/colour?
5. Are errors user-understandable and do they follow the error shape?
6. Did I change behaviour that an existing test or journey relies on? Did I update docs?
7. Is there anything I would be uncomfortable explaining to the owner? Fix it or flag it in the PR.

---

## 11. PR template

```markdown
## What
Feature IDs: POS-04
Before: …
After: …

## Plan
- Models / endpoints / screens touched
- Tests mapped to acceptance criteria (AC → test name)

## Decisions
- Choices made where the PRD was silent, and why

## How verified
- `make check` output summary, e2e journeys run, screenshots for UI

## Risks / follow-ups
```

---

## 12. When you are stuck or something is wrong

- **Ambiguous requirement:** choose the simplest behaviour consistent with the PRD and principles in §1, implement it behind a clearly named setting if it's a policy choice, and log it.
- **The docs are wrong or contradict each other:** the more specific document wins (Architecture over PRD on *how*, PRD over Architecture on *what*, Design System on *look*); fix the losing document in your PR.
- **A test fails that you did not touch:** reproduce it on `main`. If it fails there too, fix it in a separate `fix/` PR first. Flaky is not a root cause; find it.
- **You can't finish a feature in one PR:** merge a safe, tested slice behind a feature flag (`core.flags`) and record the remainder in `docs/progress.md`.
- **You made a mistake that reached `main`:** revert or fix forward immediately with a `fix/` PR, and note it in the decisions log.
- Never pretend: if something wasn't run, tested or verified, say so.

---

## 13. Domain vocabulary (use these names in code)

| Term | Code name | Meaning |
|---|---|---|
| Check | `Check` | A bill for a table/order (not "Order" or "Bill") |
| Order item | `OrderItem` | One line on a check |
| Send / fire | `send_items`, `fire_course` | Release items to the kitchen |
| Ticket | `Ticket` | Kitchen view of sent items for one station |
| Bump | `bump` | Mark ticket/item done on KDS |
| 86 | `is_86d`, `eighty_six()` | Item unavailable |
| Cover | `covers` | Number of guests |
| Business day | `business_day` | Operating day per location cutoff |
| Recommendation | `Recommendation` | Any intelligence output awaiting a human |
| Stock movement | `StockMovement` | Ledger entry; on-hand = sum |

The seven intelligence domains keep their product names in code: `atlas`, `nexus`, `host`, `sage`, `vanguard`, `pulse`, `vault` under `apps/intelligence/`.

---

## 14. R0 bootstrap checklist (first sessions)

1. Create the monorepo layout from Architecture §3; move these four documents into `docs/` (this file stays at the root as `CLAUDE.md`).
2. Docker Compose stack with Postgres, Redis, MinIO, Mailpit, backend (ASGI), worker, beat, frontend; `make up` brings it up healthy.
3. Django project with `core`, `tenancy`, `accounts`, `audit`; session auth, PIN auth, devices, permissions framework, tenant-isolation and permission-coverage test harnesses, error shape, idempotency middleware, event bus.
4. Next.js app with tokens, Tailwind mapping, density/theme providers, core primitives (Button, Input, Card, Dialog, Sheet, Toast, Table, Badge, PinPad), the Desk shell and Touch shell, login + location picker, generated API client.
5. CI workflow running `make check` and building images; import-linter contracts; ESLint rule banning raw palette classes.
6. `seed_demo` with "Demo Bistro".
7. `docs/progress.md`, `docs/decisions-log.md`, ADRs 0001–0009.
8. Merge, update progress, start R1 with `MNU-01`.
