# ORION — Architecture

**Version:** 1.0 · **Date:** 2026-10-04
**Implements:** PRD v2.0. **Replaces** the v1.0 PRD's microservices / Kafka / Node / FastAPI / CockroachDB design.

---

## 1. Architecture at a glance

ORION is a **modular monolith**: one Django project split into strictly bounded domain apps, one PostgreSQL database, one Next.js frontend that serves every surface, plus Redis-backed background workers and WebSockets.

**Why not microservices (v1.0's design):** ORION is built by Claude Code agents, not 23 engineers. One codebase, one database and one deploy unit give transactional integrity across orders, inventory and payments for free, keep the whole system in an agent's context, and are far cheaper to run. Domain boundaries are enforced in code (§4) so that a domain can be extracted into a service later if scale ever demands it.

```mermaid
flowchart LR
  subgraph Clients["Browsers / PWAs"]
    POS[POS tablet]; KDS[KDS screen]; HOST[Host tablet]
    MGR[Manager web]; STAFF[Staff phone]; GUEST[Guest web R3]
  end
  subgraph Edge
    NEXT["Next.js app<br/>(SSR + static + /api proxy)"]
  end
  subgraph Backend["Django (ASGI)"]
    API["DRF REST API /api/v1"]
    WS["Channels WebSockets /ws"]
    DOM["Domain apps<br/>services · selectors · models"]
  end
  subgraph Workers
    CEL["Celery workers"]; BEAT["Celery beat"]
  end
  PG[(PostgreSQL 16)]
  RD[(Redis 7)]
  S3[(S3 object storage)]
  EXT["Stripe · Twilio · Email · Weather · Claude API"]

  Clients -->|HTTPS| NEXT
  NEXT -->|/api/* proxy| API
  Clients -->|WSS| WS
  API --> DOM
  WS --> RD
  DOM --> PG
  DOM -->|enqueue / publish| RD
  CEL --> RD
  CEL --> DOM
  BEAT --> RD
  DOM --> S3
  CEL --> EXT
  API --> EXT
  EXT -->|webhooks| API
```

---

## 2. Tech stack

Pin exact versions in lockfiles; the table names the line to use.

### 2.1 Backend

| Concern | Choice | Notes |
|---|---|---|
| Language | Python 3.12+ | Type hints everywhere |
| Framework | Django 5.2 LTS | ASGI deployment |
| API | Django REST Framework | Class-based viewsets, explicit serializers |
| API schema | drf-spectacular | OpenAPI 3.1 generated at build; source for frontend types |
| Realtime | Django Channels + channels-redis | KDS, POS, Host, dashboard live updates |
| Background jobs | Celery + Redis broker, django-celery-beat | Forecasts, notifications, reports, integrations |
| Database | PostgreSQL 16 | Single database; `psycopg` 3 |
| Cache / broker / channel layer | Redis 7 | Separate logical DBs for cache, Celery, Channels |
| Auth | Django sessions (Redis-backed) + CSRF, custom PIN backend | See §6 |
| Filtering | django-filter | |
| Files | django-storages → S3 (a local media volume in Docker Compose) | Signed URLs only |
| Money | Integer minor units + location currency | No floats, no `Decimal` for stored money |
| Server | uvicorn (ASGI) behind gunicorn workers | |
| Payments | `stripe` Python SDK; Stripe Terminal server-driven integration | No card data touches ORION |
| LLM | `anthropic` Python SDK | Model set by `ORION_LLM_MODEL` (default `claude-sonnet-5-5`) |
| Package manager | uv | `pyproject.toml` + `uv.lock` |
| Quality | ruff (lint + format), mypy + django-stubs (strict on `apps/*/services.py` and `selectors.py`), pytest, pytest-django, factory_boy, freezegun | |
| Errors / logs | Sentry SDK, structlog (JSON) | Request ID middleware |

### 2.2 Frontend

| Concern | Choice | Notes |
|---|---|---|
| Framework | **Next.js (current stable, App Router), TypeScript strict** | Chosen over Vite because one app serves SSR pages (guest, booking widget, manager) and client-heavy PWAs (POS, KDS) with one router and a built-in API proxy |
| Styling | Tailwind CSS + CSS variables from `02-DESIGN-SYSTEM.md` | |
| Components | shadcn/ui on Radix UI, Phosphor icons | |
| Server state | TanStack Query | All API reads/writes |
| Client state | Zustand | POS cart, UI state |
| Forms | React Hook Form + Zod | |
| API client | openapi-typescript + openapi-fetch, generated from the DRF schema | Never hand-write API types |
| Tables / charts | TanStack Table, Recharts | |
| Offline | Dexie (IndexedDB) outbox + Serwist service worker | POS, KDS, Host, Staff are installable PWAs |
| Realtime | Native WebSocket wrapper with reconnect + resubscribe | |
| i18n | next-intl | English only until R4, but no hard-coded UI strings |
| Package manager | pnpm | |
| Quality | ESLint, Prettier, Vitest + Testing Library, Playwright (+ axe-core) | |

### 2.3 Infrastructure

> **Status (2026-11-08):** ORION runs only in GitHub Codespaces (`docs/DEPLOY-CODESPACES.md`). The Production column below is a reference design, not a deployed setup; the production host is undecided and needs an owner decision.

| Concern | Local | Production (reference) |
|---|---|---|
| Orchestration | Docker Compose: `web`, `worker`, `beat`, `frontend`, `postgres`, `redis`, `mailpit` | Containers on AWS ECS Fargate (or any container host) |
| Database | Postgres container | Managed Postgres (RDS), PITR backups, daily snapshot |
| Redis | Container | Managed Redis (ElastiCache) |
| Files | Local media volume | S3 + CloudFront |
| Email/SMS | Mailpit, console SMS | SendGrid, Twilio |
| CI/CD | — | GitHub Actions: lint → typecheck → test → build images → deploy staging → manual promote to prod |
| Secrets | `.env` (never committed; `.env.example` is) | AWS Secrets Manager → env vars |

---

## 3. Repository layout

```
orion/
├── CLAUDE.md                     # AI agent guide (root of truth for agents)
├── docs/
│   ├── 01-PRD.md
│   ├── 02-DESIGN-SYSTEM.md
│   ├── 03-ARCHITECTURE.md
│   └── adr/                      # Architecture Decision Records (0001-*.md)
├── docker-compose.yml
├── .env.example
├── .github/workflows/ci.yml
├── backend/
│   ├── pyproject.toml  uv.lock
│   ├── manage.py
│   ├── config/                   # settings/{base,local,test,prod}.py, urls.py, asgi.py, celery.py
│   ├── apps/
│   │   ├── core/                 # base models, money, ids, pagination, errors, event bus, tenancy mixins
│   │   ├── tenancy/              # Organization, Brand, Location, Device
│   │   ├── accounts/             # User, Membership(role@location), auth, PIN, permissions
│   │   ├── audit/                # append-only AuditEntry
│   │   ├── menu/                 # Menu, Category, Item, ModifierGroup, TaxCategory, 86 list
│   │   ├── orders/               # Check, OrderItem, Course, discounts, voids (POS domain)
│   │   ├── payments/             # Payment, Refund, CashDrawer, Stripe adapter
│   │   ├── kitchen/              # Station, Ticket, TicketItem, PrepList, WasteEntry
│   │   ├── floor/                # FloorPlan, Table, Reservation, WaitlistEntry
│   │   ├── inventory/            # Ingredient, UnitConversion, StockMovement, Supplier, PurchaseOrder, Count
│   │   ├── staff/                # Employee, Availability, TimeOff, Shift, TimeEntry, TipPool
│   │   ├── guests/               # Guest, GuestVisit, consent flag, GDPR registry
│   │   ├── engagement/           # Guest DNA (derived), loyalty ledger and redemption, campaigns, feedback (R3)
│   │   ├── display/              # CustomerDisplay pointer, live customer-facing feed (POS-11)
│   │   ├── reporting/            # EOD, dashboards, exports (read-only over other domains' selectors)
│   │   ├── intelligence/         # atlas/, nexus/, host/, sage/, vanguard/, pulse/, vault/, Recommendation
│   │   ├── assistant/            # ORION Assistant: LLM client, tools, conversation log
│   │   ├── notifications/        # in-app, email, SMS dispatch
│   │   ├── accounting/           # chart of accounts, immutable journal, period locks, statements; optional QuickBooks/Xero sync
│   │   ├── finance/              # expenses, cash flow, multi-location P&L
│   │   ├── printing/             # print bridge: jobs, ESC/POS formats, retries
│   │   ├── public/               # guest-facing booking, QR ordering, feedback
│   │   ├── publicapi/            # API keys, webhooks for third parties
│   │   ├── partners/             # delivery marketplaces and Google booking connections
│   │   └── integrations/         # adapters: stripe, twilio, email, weather, llm (+ fakes)
│   └── tests/                    # cross-app tests: tenancy isolation, permissions coverage, E2E API flows
└── frontend/
    ├── package.json  pnpm-lock.yaml
    ├── next.config.ts            # rewrites /api/* and /ws/* to backend in dev
    ├── src/
    │   ├── app/
    │   │   ├── (auth)/login/
    │   │   ├── (manager)/m/[locationId]/...   # Desk shell
    │   │   ├── (org)/org/                     # organisation-wide overview
    │   │   ├── (display)/display/             # customer-facing display
    │   │   ├── (pos)/pos/                     # Touch, PWA
    │   │   ├── (kds)/kds/[stationId]/         # Touch, PWA, dark (`/kds` until stations land in R1)
    │   │   ├── (host)/host/
    │   │   ├── (staff)/me/                    # phone PWA
    │   │   └── (public)/{book,t,feedback,unsubscribe}/  # guest pages
    │   ├── components/ui/        # design-system primitives
    │   ├── components/<domain>/  # composite components
    │   ├── lib/api/              # generated schema.d.ts + typed client
    │   ├── lib/realtime/         # WebSocket client
    │   ├── lib/offline/          # Dexie outbox + sync engine
    │   ├── styles/tokens.css
    │   └── i18n/
    └── e2e/                      # Playwright journeys J-01..J-13
```

---

## 4. System boundaries

### 4.1 Domain boundaries inside the monolith

Each app under `backend/apps/` is a bounded context with a public interface:

| File | Role | Who may import it |
|---|---|---|
| `models.py` | Persistence | **Only its own app** (and migrations) |
| `services.py` | All writes / business rules; functions take explicit args, run in `transaction.atomic`, return domain objects | Own app's API, other apps' services, Celery tasks |
| `selectors.py` | All non-trivial reads; return querysets or dataclasses, always tenant-scoped | Own API, other apps, reporting, assistant tools |
| `events.py` | Domain events this app publishes (dataclasses) | Anyone may subscribe |
| `api/` | Serializers, viewsets, URL routes, permissions | Only `config/urls.py` |
| `tasks.py` | Celery tasks; thin wrappers calling services | Celery |

Rules:
- **No cross-app model imports.** `orders` never queries `inventory.models` directly; it calls `inventory.services.deplete_for_order_items(...)` or reacts to events. Enforced by `import-linter` contracts in CI.
- **Dependency direction** (lower may not import higher): `core` ← `tenancy` ← `accounts`/`audit` ← `menu` ← `inventory`, `floor`, `staff`, `guests` ← `orders` ← `payments`, `kitchen` ← `engagement` ← `display`, then `reporting`, `intelligence` ← `assistant`. `engagement` sits above `payments` because redeeming a loyalty reward applies a discount through the orders service; it reacts to `CheckClosed`, `CheckReopened` and `CheckVoided` by event. `notifications` and `integrations` are leaf utilities usable by anyone. Upward communication happens only through events.
- Views are thin: parse/validate with serializers, call one service or selector, serialize the result.

### 4.2 External boundaries and trust zones

| Zone | Contents | Trust |
|---|---|---|
| Public internet | Guest web, booking widget, QR ordering, webhooks | Untrusted. Rate-limited, captcha on public forms (R3), webhooks verified by signature |
| Staff devices | POS/KDS/Host/Staff PWAs | Authenticated users on registered devices; still untrusted input — the server re-validates every price, total and permission |
| Backend | Django web, workers | Trusted; only component with DB credentials |
| Data stores | Postgres, Redis, S3 | Private network only |
| Third parties | Stripe, Twilio, email, weather, Anthropic | Reached only via `apps/integrations` adapters; timeouts, retries, circuit-breaking; failures never break the POS write path |
| LLM | Claude API | Receives only data the requesting user may see, minimized; has **no** direct DB or write access (§7.6) |

**Card data boundary:** card numbers never enter ORION. In-person: Stripe Terminal server-driven readers. Online: Stripe Payment Element. ORION stores Stripe IDs, last4, brand.

---

## 5. Data architecture

### 5.1 Conventions

- Primary keys: UUIDv7 (`core.ids.uuid7`), sortable and safe to generate on the client (offline POS).
- Every tenant-owned model inherits `core.models.TenantModel` (`organization` FK, `created_at`, `updated_at`, `created_by`); location-owned models inherit `LocationModel` (+ `location` FK).
- Default manager is **not** auto-filtered (avoids magic); every selector and viewset must scope by tenant explicitly through `TenantScopedQuerySet.for_org(org)` / `.for_location(loc)`. A test (`tests/test_tenant_isolation.py`) creates two orgs and hits every registered endpoint to prove isolation. Postgres Row-Level Security is a planned R4 defense-in-depth layer.
- Money: `MoneyField` = `BigIntegerField` of minor units; currency comes from the location. Rounding half-up per line; totals computed server-side by `orders.services.price_check()`.
- Time: store UTC (`timestamptz`); business-day logic uses the location's timezone and cutoff (`core.time.business_day(location, dt)`).
- Soft delete only for configuration (menu items, ingredients) via `archived_at`; transactional records are never deleted.
- Append-only tables: `audit.AuditEntry`, `inventory.StockMovement`, `payments.Payment` (state changes create new rows or status transitions with history), enforced by DB grants and model `save()` guards.

### 5.2 Core entities (R1)

```mermaid
erDiagram
  Organization ||--o{ Brand : has
  Brand ||--o{ Location : has
  Organization ||--o{ Membership : grants
  User ||--o{ Membership : holds
  Location ||--o{ Device : registers
  Menu ||--o{ Category : contains
  Category ||--o{ Item : contains
  Item ||--o{ ItemModifierGroup : uses
  Item ||--|| Recipe : "made by"
  Recipe ||--o{ RecipeLine : has
  RecipeLine }o--|| Ingredient : "uses (or sub-recipe)"
  Location ||--o{ Table : has
  Table ||--o{ Check : "seated at"
  Check ||--o{ OrderItem : contains
  OrderItem }o--|| Item : of
  OrderItem ||--o{ OrderItemModifier : has
  Check ||--o{ Payment : "paid by"
  OrderItem ||--o{ TicketItem : "routed as"
  Ticket ||--o{ TicketItem : contains
  Station ||--o{ Ticket : shows
  Ingredient ||--o{ StockMovement : ledger
  Supplier ||--o{ PurchaseOrder : receives
  PurchaseOrder ||--o{ POLine : has
  Location ||--o{ Reservation : books
  Guest ||--o{ Reservation : makes
  Guest ||--o{ Check : "linked to"
  Employee ||--o{ Shift : works
  Employee ||--o{ TimeEntry : clocks
```

### 5.3 State machines

Implemented as explicit transition functions in services (no free-form status writes). Invalid transitions raise `core.errors.InvalidTransition`.

- **Check:** `open → (sent items) → closed` ; `open → voided` (manager). Closed requires `paid_total == total`. Reopen requires manager + audit.
- **OrderItem:** `unsent → sent → (made) → served` ; `unsent → removed` ; `sent → voided(made|not_made)`.
- **Ticket:** `new → in_progress → done → (recalled → in_progress)`.
- **Payment:** `pending → succeeded | failed | canceled` ; `succeeded → refunded | partially_refunded`.
- **Reservation:** `booked → confirmed → arrived → seated → completed` ; `→ canceled | no_show`.
- **PurchaseOrder:** `draft → sent → partially_received → received` ; `draft|sent → canceled`.
- **Table:** derived from active check/reservation state plus manual `needs_cleaning → available`.

### 5.4 Domain events

Published in-process by services via `core.events.publish(event)`, dispatched **after commit** (`transaction.on_commit`). Handlers are either synchronous (cheap, same request) or enqueue a Celery task. Each event also fans out to WebSocket groups where clients care.

| Event | Producer | Consumers |
|---|---|---|
| `OrderItemsSent` | orders | kitchen (create tickets), inventory (deplete), realtime (POS/KDS), intelligence.nexus |
| `OrderItemVoided` | orders | kitchen (remove), inventory (reverse if not made), audit, intelligence.vault |
| `TicketBumped` / `TicketCompleted` | kitchen | orders (mark made), realtime (POS "ready"), nexus (cook times) |
| `CheckClosed` | orders | floor (table state), guests (visit), reporting cache, vault, engagement (loyalty points, feedback survey) |
| `CheckChanged` | orders | display (refreshes the customer display when the presented check changes) |
| `CheckReopened` / `CheckVoided` | orders | engagement (give back earned points, release redeemed rewards) |
| `FeedbackReceived` | engagement | intelligence.pulse (low-score alert), notifications |
| `PaymentSucceeded` / `PaymentFailed` | payments | orders (paid total), realtime |
| `StockBelowReorderPoint` | inventory | menu (auto-86 when zero), notifications, atlas |
| `ReservationChanged` | floor | notifications (SMS/email), realtime (Host), host intelligence |
| `ShiftPublished` | staff | notifications |
| `TimeEntryClosed` | staff | reporting (labor), vault |
| `RecommendationCreated` | intelligence | notifications, realtime (alerts feed) |

If an event-driven step must be durable (e.g. sending SMS), the handler enqueues a Celery task; tasks are idempotent and keyed by event ID.

**Direction rule.** A handler lives in the app that imports the event, so only a *higher* app can subscribe to a *lower* app's event (e.g. `kitchen` subscribes to `OrderItemsSent`). Where the table lists a consumer that sits *below* the producer (inventory depleting on send, orders marking items made on bump, orders recording a payment, floor updating table state on close, menu auto-86 from inventory), the producer calls the lower app's service directly after commit (`transaction.on_commit`, with a Celery retry when the step must be durable). The effect is the same; the import graph stays one-way and `import-linter` keeps enforcing it.

---

## 6. Identity, tenancy and permissions

- **Users:** one `User` per human (email login). **Membership** = (user, organization, location or null for org-wide, role). Effective permissions for a request = union of the user's roles at the request's location.
- **Request context:** every authenticated API call carries the active location in the URL (`/api/v1/locations/{location_id}/...`) for location-scoped resources; middleware resolves `request.org`, `request.location`, `request.permissions` and rejects mismatches with 404 (not 403, to avoid leaking existence).
- **Sessions:** Django session cookie (HttpOnly, Secure, SameSite=Lax) issued by the API through the Next.js same-origin proxy; CSRF token required on unsafe methods. Back-office sessions expire after 12 h idle; MFA for Owner/GM [R2].
- **Devices & PIN:** a registered `Device` (POS/KDS/Host/Display) holds a long-lived device token in an HttpOnly cookie (stored server-side only as a keyed digest). On a registered device, staff switch user with a PIN; this creates a short-lived (8 h) user session bound to that device and location: it stops working if the device cookie is missing or different, and reaches no other location. PINs are stored as keyed digests, unique per organization, with a per-device lockout. KDS devices can run with a device-only session (no user) restricted to kitchen endpoints; a customer display runs device-only and can read only the display feed (`display.view`).
- **Permissions:** string permissions (`orders.void_sent_item`, `inventory.approve_count`, `reports.view_financials`…) mapped to roles in `accounts/permissions.py`. DRF permission class `HasPermission("...")` is declared on every view action; `tests/test_permissions_coverage.py` fails if any route lacks one. Approval flows (manager PIN on a server's device) issue a single-use, action-scoped approval token checked by the service.

| Permission (examples) | Owner | GM | Shift Mgr | Chef | Server | Cashier | Host | Cook | Staff |
|---|---|---|---|---|---|---|---|---|---|
| orders.create / send | ✓ | ✓ | ✓ | | ✓ | ✓ | | | |
| orders.void_sent_item | ✓ | ✓ | ✓ | | approval | approval | | | |
| payments.refund | ✓ | ✓ | ✓ | | | | | | |
| menu.edit | ✓ | ✓ | | ✓ | | | | | |
| inventory.receive / count | ✓ | ✓ | ✓ | ✓ | | | | | |
| inventory.approve_count | ✓ | ✓ | | ✓ | | | | | |
| floor.manage_reservations | ✓ | ✓ | ✓ | | | | ✓ | | |
| kitchen.bump | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| staff.publish_schedule | ✓ | ✓ | | | | | | | |
| reports.view_financials | ✓ | ✓ | shift only | food cost | | | | | |
| intelligence.approve | ✓ | ✓ | some | some | | | | | |
| self.schedule / clock / requests | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |

---

## 7. Key data flows

### 7.1 Send an order (J-01 core path)

```mermaid
sequenceDiagram
  participant POS as POS (browser)
  participant API as DRF API
  participant SVC as orders.services
  participant DB as Postgres
  participant BUS as core.events (on_commit)
  participant KIT as kitchen
  participant INV as inventory
  participant WS as Channels/Redis
  participant KDS as KDS (browser)

  POS->>API: POST /locations/{id}/checks/{check}/send  (Idempotency-Key, client item UUIDs)
  API->>SVC: send_items(check, item_ids, actor)
  SVC->>DB: BEGIN; lock check; validate items, modifiers, 86 status; price server-side; mark sent; COMMIT
  SVC-->>API: Check (repriced)
  API-->>POS: 200 Check
  BUS->>KIT: OrderItemsSent → create Tickets per station
  BUS->>INV: OrderItemsSent → StockMovements (recipe × qty ÷ yield)
  KIT->>WS: group "loc:{id}:station:{sid}" ticket.created
  WS-->>KDS: ticket.created (< 1 s)
  INV->>BUS: StockBelowReorderPoint (if crossed)
```

Ticket creation runs synchronously after commit in the same process (fast, keeps KDS latency low); inventory depletion runs synchronously too but failures are caught, logged and retried by a Celery task so they never block service.

### 7.2 Offline POS sync (POS-09)

1. Every check, order item and cash payment gets a UUIDv7 on the client.
2. Mutations are written to a Dexie **outbox** and applied optimistically to local state.
3. The sync engine drains the outbox in order when online, sending each mutation with `Idempotency-Key = mutation UUID`. The server stores processed keys (24 h+, Postgres table `core_idempotency`) and returns the original response on replay.
4. Conflicts (e.g. item 86'd while offline, check closed elsewhere) return `409` with a machine-readable reason; POS surfaces them to the server for resolution and never silently drops data.
5. Menu, tables and 86 list are cached locally (service worker + IndexedDB) and refreshed on reconnect and via WebSocket.
6. Card payments are blocked offline with a clear message; cash is allowed.

### 7.3 Payments

- In person: POS calls `POST /payments/terminal-intents` → backend creates a Stripe PaymentIntent and hands it to the reader (server-driven) → reader result arrives via Stripe webhook → `payments.services.record_stripe_event()` → `PaymentSucceeded` → POS notified over WebSocket.
- Webhooks: `/api/v1/webhooks/stripe` verifies signature, stores the raw event (`integrations.WebhookEvent`, unique on provider event ID) and processes it in Celery idempotently.
- Reconciliation: nightly VAULT task compares Stripe balance transactions to ORION payments.

### 7.4 Realtime channels

Single WebSocket per client at `/ws/` authenticated by session/device cookie. Clients subscribe to groups; the server checks permission per subscription.

| Group | Messages |
|---|---|
| `loc:{id}:station:{sid}` | ticket.created / updated / bumped / recalled |
| `loc:{id}:pos` | check.updated, item.ready, menu.86_changed, payment.result |
| `loc:{id}:floor` | table.state_changed, reservation.changed, waitlist.changed |
| `loc:{id}:dashboard` | metrics.tick (throttled 5 s), alert.created |
| `user:{id}` | notification.created, approval.requested |

Messages are hints carrying the changed resource ID and a version; clients refetch or patch their TanStack Query cache. On reconnect, clients refetch current state (no reliance on missed messages).

### 7.5 Intelligence pipeline (R2)

```
Celery beat ──► intelligence.<domain>.tasks.run(location)   (nightly / hourly / on event)
                  │ reads via selectors (sales, stock, reservations, shifts, weather)
                  ▼
           domain model (rules/stats in R2; ML later behind same interface)
                  │
                  ▼
     Recommendation(domain, kind, payload, explanation, confidence, expires_at, status)
                  │ RecommendationCreated
                  ▼
   alerts feed / inline UI ──► human approves ──► owning domain's service executes
                                                   (e.g. inventory.services.create_po_from_recommendation)
```

- Each domain exposes `generate(location, as_of) -> list[Recommendation]` and is unit-tested with fixture data and frozen time.
- Forecasts are stored (`intelligence.Forecast`: item, location, period, value, lower, upper, model_version) so accuracy can be measured against actuals.
- Models are versioned strings; switching from rules to ML requires a backtest report showing improvement on held-out data (documented in an ADR).

### 7.6 ORION Assistant (AI-ASSIST-01)

- `POST /api/v1/locations/{id}/assistant/messages` → `assistant.services.respond()` calls the Claude API with a system prompt, the conversation, and a **tool catalogue**.
- Tools are thin wrappers over **selectors** (read-only), executed server-side with the **requesting user's** permissions and location scope: `sales_summary`, `top_items`, `waste_report`, `labor_summary`, `stock_levels`, `reservations_for`, `recommendations_open`.
- "Action" tools (`draft_purchase_order`, `draft_shift_change`) only create `Recommendation` rows with `source="assistant"`; a human approves them in the normal UI.
- Responses stream to the browser (SSE through the Next.js proxy). Every turn, tool call, input and output is persisted (`assistant.Conversation`, `assistant.ToolCall`) for audit.
- Guardrails: per-org monthly token budget, PII minimization in tool outputs (guest names omitted unless asked and permitted), timeouts with graceful fallback text.

---

## 8. Integrations and devices

All external systems sit behind `apps/integrations/<provider>/` with a `Protocol` interface, a real adapter and a fake adapter. Settings choose the adapter (`INTEGRATIONS_MODE=fake` in local/test). Outbound calls: 10 s timeout, retries with exponential backoff in Celery, never inside a POS request path except Stripe intent creation.

**Printing ("print bridge"):** browsers cannot open raw sockets to ESC/POS printers. Printers with a built-in HTTP print API (Epson ePOS-Print, Star WebPRNT) are called directly from the POS/KDS browser on the local network through `frontend/src/lib/print`: a `PrintDriver` interface, an Epson driver, a Star driver and a `FakePrintDriver` for tests, chosen by the printer's `driver` setting (`bridge`, `epson_epos`, `star_webprnt`) with its LAN `host` and `use_https`. The server stays the single source of truth: it still renders the ESC/POS bytes and queues every job (idempotent). For a browser-driven printer the browser then claims the job (`POST .../print/jobs/{id}/browser-claim`, a 60 s lease), wraps the bytes in the vendor's XML, posts them to the printer and reports the result (`.../browser-result`). Any failure (an https page calling a plain-http printer is blocked as mixed content, CORS, refused, timeout, offline, printer error) is reported and puts the job straight into the bridge queue, so it still prints. A job for such a printer is hidden from the bridge for 20 s so the two paths never print it twice; if the browser dies without reporting, the lease expires and the bridge takes it. The local bridge (Python, standard library only, on a mini-PC) serves printers without HTTP support and as the fallback, and is built: the `printing` app renders ESC/POS bytes and queues jobs per printer, and the bridge pulls them over outbound HTTPS and writes them to the printer's raw port (`apps/integrations/printing/`, protocol in `docs/print-bridge.md`).

**Cash drawer:** opened via the receipt printer's drawer kick command.

---

## 9. API conventions

- Base path `/api/v1/`. Location-scoped resources under `/api/v1/locations/{location_id}/...`; org-scoped under `/api/v1/org/...`.
- JSON, `snake_case` fields, ISO-8601 UTC timestamps, money as `{ "amount": 1250, "currency": "USD" }`.
- Pagination: cursor-based (`?cursor=`), default 50, max 200.
- Filtering via query params (`?status=open&created_after=`); sorting `?ordering=-created_at`.
- Writes that create money-bearing or order records accept and require `Idempotency-Key`.
- Concurrency: mutable resources return `version`; updates send `If-Match` / `version`, server returns `409` on mismatch.
- Errors (always this shape):
  ```json
  { "error": { "code": "item_86d", "message": "Ribeye is out of stock.", "fields": {"items[2]": ["unavailable"]}, "request_id": "01J..." } }
  ```
- Status codes: 400 validation, 401 unauthenticated, 403 lacking permission (known resource), 404 not found or other tenant, 409 conflict/invalid transition, 422 business rule, 429 rate limit.
- Schema: `drf-spectacular` generates `openapi.yaml` in CI; the frontend regenerates `schema.d.ts`; CI fails if the committed schema is stale.
- Webhooks in (Stripe, Twilio) under `/api/v1/webhooks/{provider}`; webhooks out (R4) signed with HMAC-SHA256.

---

## 10. Non-functional design

| Requirement | How |
|---|---|
| POS p95 < 300 ms | Indexed tenant/location FKs, `select_related`/`prefetch_related` in selectors, no N+1 (pytest `django_assert_max_num_queries` on hot endpoints), no external calls in request path |
| KDS < 1 s | Ticket creation on commit + Channels push; KDS keeps a local queue |
| Dashboards < 2 s | Pre-aggregated daily tables (`reporting.DailyItemSales`, `DailyLabor`) refreshed by events + nightly rebuild; Redis cache 30 s for live tiles |
| Availability | Stateless web/worker containers ×2 minimum, health checks `/healthz` (liveness) `/readyz` (DB+Redis), rolling deploys, migrations backward-compatible (expand → migrate → contract) |
| Backups | Managed Postgres PITR (7 days) + daily snapshots (30 days); restore drill quarterly |
| Security | Django security middleware, HSTS, CSP via Next.js headers, rate limiting (DRF throttles + edge), dependency scanning (pip-audit, pnpm audit, Dependabot), secrets never in repo, encrypted fields for documents/DOB, S3 private with signed URLs |
| Observability | structlog JSON with `request_id`, `org_id`, `location_id`, `user_id`; Sentry for both apps; Celery task metrics; uptime checks; slow-query log |
| Scale path | Vertical DB first, read replica for reporting (R3), partition `StockMovement`/`AuditEntry` by month when > 50 M rows, extract a domain into a service only with an ADR |

---

## 11. Environments

| Env | Purpose | Data |
|---|---|---|
| local | Docker Compose, fakes for all integrations | `manage.py seed_demo` creates "Demo Bistro" with menu, staff, 90 days of synthetic history |
| test | CI | Factories, ephemeral Postgres/Redis services |
| staging | Pre-prod, Stripe test mode, real email/SMS to allow-listed numbers | Seeded demo + anonymized fixtures |
| production | Live | Real |

---

## 12. Architecture decisions (summary)

Full ADRs live in `docs/adr/`. Initial set to be written in R0:

| # | Decision | Status |
|---|---|---|
| 0001 | Modular monolith (Django) instead of microservices | Accepted |
| 0002 | Next.js App Router over Vite SPA | Accepted (owner allowed either) |
| 0003 | PostgreSQL single database, shared schema multi-tenancy with explicit scoping | Accepted |
| 0004 | Session cookies via same-origin proxy instead of JWT in browser | Accepted |
| 0005 | Celery + Redis for jobs; Channels + Redis for realtime; no Kafka | Accepted |
| 0006 | UUIDv7 IDs and idempotency keys to support offline POS | Accepted |
| 0007 | Integer minor units for money | Accepted |
| 0008 | Intelligence starts rule-based; ML requires backtest ADR | Accepted |
| 0009 | Claude API for assistant, read-only tools, drafts only | Accepted |
