# ORION

ORION is an all-in-one restaurant operating system: POS, kitchen display, floor and reservations, inventory and purchasing, staff and scheduling, guests and loyalty, finance, and an intelligence layer, on one data model.

## Documents

| Document | What it covers |
|---|---|
| [docs/01-PRD.md](docs/01-PRD.md) | Scope, user journeys, feature specs and release plan (R0 to R4) |
| [docs/02-DESIGN-SYSTEM.md](docs/02-DESIGN-SYSTEM.md) | Design tokens, layout guidelines, component styling |
| [docs/03-ARCHITECTURE.md](docs/03-ARCHITECTURE.md) | Tech stack, data flow, system boundaries, conventions |
| [CLAUDE.md](CLAUDE.md) | Ground rules for AI agents building ORION |
| [docs/progress.md](docs/progress.md) | Status of every feature ID |
| [docs/decisions-log.md](docs/decisions-log.md) · [docs/adr/](docs/adr/) | Product decisions and architecture decisions |

## Run it

With Docker:

```bash
cp .env.example .env
make up      # Postgres, Redis, MinIO, Mailpit, Django (ASGI), Celery worker + beat, Next.js
make seed    # Demo Bistro
```

Without Docker (Postgres 16 and Redis 7 running locally, Python 3.12 with `uv`, Node 22 with `pnpm`):

```bash
cp .env.example .env
make install migrate seed
cd backend && uv run uvicorn config.asgi:application --port 8000   # API on :8000
cd frontend && pnpm dev                                           # app on :3000, proxies /api to :8000
```

Open http://localhost:3000 and sign in as `gm@demo.orion.local` with password `orion-demo-2026`. Other demo users are `owner`, `shift`, `chef`, `server`, `server2`, `cashier`, `host`, `cook` and `staff` at the same domain; their PINs run 1000 to 9000. To try a tablet surface, create a code under Devices, then open `/pos`, `/kds` or `/host` in another browser.

Mailpit (password reset emails) is at http://localhost:8025 with Docker.

## Screens

ORION has several surfaces. Each is a route group in `frontend/src/app` with its own shell, density and sign-in. Routes use `[locationId]` for the location, `[token]` for a signed link and `[slug]` for a restaurant's public name.

### Sign in and location

| Route | What it is |
|---|---|
| `/login`, `/forgot-password`, `/reset-password` | Email and password sign-in, with a two-step code for owners and general managers |
| `/locations` | Pick the location to work in |
| `/org` | All locations: finance figures side by side across every location the owner can see |

### Back office (Desk): `/m/[locationId]/...`

For managers and owners on a laptop. The sidebar shows only what the signed-in role may use.

| Area | Routes | Features |
|---|---|---|
| Today and reports | `/` (Today), `/reports` | Live sales and covers, daily and period reports (PLT-06, FIN-01 to FIN-03) |
| Intelligence | `/alerts`, `/forecast`, `/vault`, `/pulse`, `/assistant` | Alerts feed with approve, snooze and dismiss; demand forecast and prep list; money and loss watch; guest win-back; the ORION Assistant, which only drafts (PLT-07, AI-*) |
| Menu | `/menu`, `/menu/menus`, `/menu/modifiers`, `/menu/items/[itemId]`, `/menu/eighty-six`, `/menu/engineering` | Items, menus and dayparts, modifier groups, 86 list, margin and popularity matrix (MNU-01 to MNU-06) |
| Floor | `/floor`, `/reservations` | Floor plan editor, reservations and waitlist (FOH-01 to FOH-04) |
| Inventory | `/inventory`, `/inventory/ingredients/[ingredientId]`, `/counts`, `/suppliers`, `/purchase-orders`, `/transfers`, `/prep`, `/zones` | Stock on hand, counts, suppliers, purchase orders, transfers between locations, prep, storage zones (INV-01 to INV-08) |
| People | `/schedule`, `/team`, `/timesheets` | Shifts, staff records, time and pay (STF-01 to STF-07) |
| Guests | `/guests`, `/loyalty`, `/campaigns` | Guest profiles and DNA, points and rewards, campaigns and segments (GST-01 to GST-06) |
| Money | `/accounts`, `/accounts/[accountId]` | House accounts and statements (POS-04) |
| Integrations | `/integrations`, `/accounting`, `/reconciliation`, `/delivery`, `/orders`, `/failures`, `/reserve`, `/api`, `/webhooks` | Accounting sync, delivery stores and orders, Reserve with Google, API keys and webhooks (FIN-06, INT-07 to INT-10) |
| Settings | `/settings`, `/orders`, `/discounts`, `/reason-codes`, `/stations`, `/drawers`, `/printers`, `/print-queue` | Order rules, discounts, reason codes, kitchen stations, cash drawers, printers and the print queue (INT-04) |
| Admin | `/devices`, `/audit`, `/security` | Pair tablets, audit log, your two-step sign-in |

### Tablet surfaces

For staff on a shared tablet. Pair a device once from Devices with a one-time code, then staff sign in with a PIN.

| Route | Who | What it is |
|---|---|---|
| `/pos` | Servers, cashiers | Tables, order entry with modifiers, courses, split and take payment, tips, cash drawer, counter orders, receipts, print, guest rewards, upsell, offline queue (POS-01 to POS-11) |
| `/kds` | Cooks, expo | Live tickets by station, allergy alerts, bump and recall, all-day count, expo, 86, prep and waste, counter orders ready to call (KDS-01 to KDS-08) |
| `/kds/call` | Pickup area | Large "call the number" board for counter orders |
| `/host` | Host | Host stand: seat, waitlist, reservations, guest notes (FOH-01 to FOH-04) |
| `/display` | Customer | Customer-facing display: live check, then thank-you and loyalty prompt (POS-11). No staff controls |

### Staff app: `/me/[locationId]/...`

For every employee on their own phone: `/` (my shifts), `/clock` (clock in and out), `/requests` (time off and swaps), `/profile`.

### Guest pages (no sign-in)

| Route | What it is |
|---|---|
| `/book/[slug]` | Online booking widget a restaurant can embed, with deposit step (FOH-05) |
| `/book/manage/[token]` | Change or cancel a booking from the emailed link |
| `/t/[token]` | Table QR page: browse the menu, filter allergens, order, and pay your share (FOH-06) |
| `/feedback/[token]` | One-tap rating after a visit (GST-05) |
| `/unsubscribe/[token]` | Switch a message channel off |

### Design gallery

`/dev/components` shows the shared components and tokens (development only). Rules are in [docs/02-DESIGN-SYSTEM.md](docs/02-DESIGN-SYSTEM.md).

## Email

Locally, email goes to Mailpit. To send through Brevo, set these in `.env` (never commit real values):

```bash
EMAIL_HOST=smtp-relay.brevo.com
EMAIL_PORT=587
EMAIL_USE_TLS=true
EMAIL_HOST_USER=<your Brevo SMTP login>
EMAIL_HOST_PASSWORD=<your Brevo SMTP key>
DEFAULT_FROM_EMAIL="Your Restaurant <verified-sender@your-domain.com>"
```

The sender address must be verified in Brevo. Payments use Stripe test keys in `STRIPE_SECRET_KEY` and `STRIPE_PUBLISHABLE_KEY`; other live services stay on built-in fakes while `INTEGRATIONS_MODE=fake`.

## Develop

| Command | Does |
|---|---|
| `make check` | Everything CI runs: backend lint, format, mypy, import boundaries, tests; frontend lint, format, types, tests; schema drift and missing migrations |
| `make test-be` / `make test-fe` | Backend (pytest) / frontend (Vitest) tests |
| `make e2e` | Playwright journeys against a running stack. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to use a preinstalled Chromium |
| `make schema` | Regenerate `backend/openapi.yaml` and the frontend API types after API changes |
| `make migrate` / `make makemigrations` | Django migrations |
