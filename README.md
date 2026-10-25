# ORION

ORION is an all-in-one restaurant operating system: POS, kitchen display, floor and reservations, inventory and purchasing, staff and scheduling, guests and loyalty, finance, and an intelligence layer, on one data model.

## Documents

| Document | What it covers |
|---|---|
| [docs/01-PRD.md](docs/01-PRD.md) | Scope, user journeys, feature specs and release plan (R0 to R4) |
| [docs/02-DESIGN-SYSTEM.md](docs/02-DESIGN-SYSTEM.md) | Design tokens, layout guidelines, component styling |
| [docs/03-ARCHITECTURE.md](docs/03-ARCHITECTURE.md) | Tech stack, data flow, system boundaries, conventions |
| [CLAUDE.md](CLAUDE.md) | Ground rules for AI agents building ORION |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Putting ORION on a server: Docker Compose, HTTPS, first owner, backups, updates |
| [docs/DEPLOY-DIGITALOCEAN.md](docs/DEPLOY-DIGITALOCEAN.md) | Managed hosting on DigitalOcean App Platform (one spec file, about $35 to $45 a month) |
| [docs/DEPLOY-RENDER.md](docs/DEPLOY-RENDER.md) | Free demo on Render (Blueprint, limits, troubleshooting) |
| [docs/progress.md](docs/progress.md) | Status of every feature ID |
| [docs/decisions-log.md](docs/decisions-log.md) · [docs/adr/](docs/adr/) | Product decisions and architecture decisions |

## Run it

With Docker:

```bash
cp .env.example .env
make up      # Postgres, Redis, Mailpit, Django (ASGI), Celery worker + beat, Next.js
make seed    # Demo Bistro
```

In GitHub Codespaces, or anywhere `make up` fails with the backend timing out on the database, use
`make up-codespaces` then `make seed-codespaces` instead, and set port 3000 to Public in the Ports tab.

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

## Screenshots

Every screen of the running app with the demo data from `make seed`. Click an image to see it full size. Regenerate them all with `make screens` (stack running and seeded); the script is `frontend/screens/capture.ts`.

### Sign in and guests

<table><tr><td align="center" width="33%"><a href="docs/screenshots/auth-login.png"><img src="docs/screenshots/auth-login.png" alt="Sign in"></a><br><sub>Sign in</sub></td><td align="center" width="33%"><a href="docs/screenshots/auth-forgot-password.png"><img src="docs/screenshots/auth-forgot-password.png" alt="Forgot password"></a><br><sub>Forgot password</sub></td><td align="center" width="33%"><a href="docs/screenshots/auth-locations.png"><img src="docs/screenshots/auth-locations.png" alt="Location picker"></a><br><sub>Location picker</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/guest-booking.png"><img src="docs/screenshots/guest-booking.png" alt="Online booking"></a><br><sub>Online booking</sub></td></tr></table>

### Back office: today and intelligence

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-today.png"><img src="docs/screenshots/desk-today.png" alt="Today"></a><br><sub>Today</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-today-dark.png"><img src="docs/screenshots/desk-today-dark.png" alt="Today, dark theme"></a><br><sub>Today, dark theme</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-org.png"><img src="docs/screenshots/desk-org.png" alt="All locations"></a><br><sub>All locations</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-reports.png"><img src="docs/screenshots/desk-reports.png" alt="Reports"></a><br><sub>Reports</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-alerts.png"><img src="docs/screenshots/desk-alerts.png" alt="Alerts"></a><br><sub>Alerts</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-forecast.png"><img src="docs/screenshots/desk-forecast.png" alt="Forecast"></a><br><sub>Forecast</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-vault.png"><img src="docs/screenshots/desk-vault.png" alt="Vault"></a><br><sub>Vault</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-pulse.png"><img src="docs/screenshots/desk-pulse.png" alt="Pulse"></a><br><sub>Pulse</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-assistant.png"><img src="docs/screenshots/desk-assistant.png" alt="Assistant"></a><br><sub>Assistant</sub></td></tr></table>

### Back office: menu and floor

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-menu.png"><img src="docs/screenshots/desk-menu.png" alt="Menu items"></a><br><sub>Menu items</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-menus.png"><img src="docs/screenshots/desk-menus.png" alt="Menus and dayparts"></a><br><sub>Menus and dayparts</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-modifiers.png"><img src="docs/screenshots/desk-modifiers.png" alt="Modifiers"></a><br><sub>Modifiers</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-eighty-six.png"><img src="docs/screenshots/desk-eighty-six.png" alt="86 list"></a><br><sub>86 list</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-menu-engineering.png"><img src="docs/screenshots/desk-menu-engineering.png" alt="Menu engineering"></a><br><sub>Menu engineering</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-floor.png"><img src="docs/screenshots/desk-floor.png" alt="Floor plan"></a><br><sub>Floor plan</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-reservations.png"><img src="docs/screenshots/desk-reservations.png" alt="Reservations"></a><br><sub>Reservations</sub></td></tr></table>

### Back office: inventory

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-inventory.png"><img src="docs/screenshots/desk-inventory.png" alt="Stock on hand"></a><br><sub>Stock on hand</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-counts.png"><img src="docs/screenshots/desk-counts.png" alt="Counts"></a><br><sub>Counts</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-suppliers.png"><img src="docs/screenshots/desk-suppliers.png" alt="Suppliers"></a><br><sub>Suppliers</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-purchase-orders.png"><img src="docs/screenshots/desk-purchase-orders.png" alt="Purchase orders"></a><br><sub>Purchase orders</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-transfers.png"><img src="docs/screenshots/desk-transfers.png" alt="Transfers"></a><br><sub>Transfers</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-prep.png"><img src="docs/screenshots/desk-prep.png" alt="Prep"></a><br><sub>Prep</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-zones.png"><img src="docs/screenshots/desk-zones.png" alt="Storage zones"></a><br><sub>Storage zones</sub></td></tr></table>

### Back office: people and guests

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-schedule.png"><img src="docs/screenshots/desk-schedule.png" alt="Schedule"></a><br><sub>Schedule</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-team.png"><img src="docs/screenshots/desk-team.png" alt="Team"></a><br><sub>Team</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-timesheets.png"><img src="docs/screenshots/desk-timesheets.png" alt="Timesheets"></a><br><sub>Timesheets</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-guests.png"><img src="docs/screenshots/desk-guests.png" alt="Guests"></a><br><sub>Guests</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-loyalty.png"><img src="docs/screenshots/desk-loyalty.png" alt="Loyalty"></a><br><sub>Loyalty</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-campaigns.png"><img src="docs/screenshots/desk-campaigns.png" alt="Campaigns"></a><br><sub>Campaigns</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-accounts.png"><img src="docs/screenshots/desk-accounts.png" alt="House accounts"></a><br><sub>House accounts</sub></td></tr></table>

### Back office: integrations

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-integrations.png"><img src="docs/screenshots/desk-integrations.png" alt="Integrations"></a><br><sub>Integrations</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-accounting.png"><img src="docs/screenshots/desk-integrations-accounting.png" alt="Accounting"></a><br><sub>Accounting</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-reconciliation.png"><img src="docs/screenshots/desk-integrations-reconciliation.png" alt="Reconciliation"></a><br><sub>Reconciliation</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-delivery.png"><img src="docs/screenshots/desk-integrations-delivery.png" alt="Delivery"></a><br><sub>Delivery</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-orders.png"><img src="docs/screenshots/desk-integrations-orders.png" alt="Delivery orders"></a><br><sub>Delivery orders</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-failures.png"><img src="docs/screenshots/desk-integrations-failures.png" alt="Failures"></a><br><sub>Failures</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-reserve.png"><img src="docs/screenshots/desk-integrations-reserve.png" alt="Reserve with Google"></a><br><sub>Reserve with Google</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-api.png"><img src="docs/screenshots/desk-integrations-api.png" alt="API keys"></a><br><sub>API keys</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-integrations-webhooks.png"><img src="docs/screenshots/desk-integrations-webhooks.png" alt="Webhooks"></a><br><sub>Webhooks</sub></td></tr></table>

### Back office: settings and admin

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-settings.png"><img src="docs/screenshots/desk-settings.png" alt="Settings"></a><br><sub>Settings</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-settings-orders.png"><img src="docs/screenshots/desk-settings-orders.png" alt="Order rules"></a><br><sub>Order rules</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-settings-discounts.png"><img src="docs/screenshots/desk-settings-discounts.png" alt="Discounts"></a><br><sub>Discounts</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-settings-reason-codes.png"><img src="docs/screenshots/desk-settings-reason-codes.png" alt="Reason codes"></a><br><sub>Reason codes</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-settings-stations.png"><img src="docs/screenshots/desk-settings-stations.png" alt="Kitchen stations"></a><br><sub>Kitchen stations</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-settings-drawers.png"><img src="docs/screenshots/desk-settings-drawers.png" alt="Cash drawers"></a><br><sub>Cash drawers</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-settings-printers.png"><img src="docs/screenshots/desk-settings-printers.png" alt="Printers"></a><br><sub>Printers</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-settings-print-queue.png"><img src="docs/screenshots/desk-settings-print-queue.png" alt="Print queue"></a><br><sub>Print queue</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-devices.png"><img src="docs/screenshots/desk-devices.png" alt="Devices"></a><br><sub>Devices</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/desk-audit.png"><img src="docs/screenshots/desk-audit.png" alt="Audit log"></a><br><sub>Audit log</sub></td><td align="center" width="33%"><a href="docs/screenshots/desk-security.png"><img src="docs/screenshots/desk-security.png" alt="Security"></a><br><sub>Security</sub></td></tr></table>

### Tablets

<table><tr><td align="center" width="33%"><a href="docs/screenshots/pos-register.png"><img src="docs/screenshots/pos-register.png" alt="POS: pair tablet"></a><br><sub>POS: pair tablet</sub></td><td align="center" width="33%"><a href="docs/screenshots/tablet-pin.png"><img src="docs/screenshots/tablet-pin.png" alt="PIN sign-in"></a><br><sub>PIN sign-in</sub></td><td align="center" width="33%"><a href="docs/screenshots/pos-tables.png"><img src="docs/screenshots/pos-tables.png" alt="POS: tables"></a><br><sub>POS: tables</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/kds-stations.png"><img src="docs/screenshots/kds-stations.png" alt="KDS: choose station"></a><br><sub>KDS: choose station</sub></td><td align="center" width="33%"><a href="docs/screenshots/kds-grill.png"><img src="docs/screenshots/kds-grill.png" alt="KDS: grill tickets"></a><br><sub>KDS: grill tickets</sub></td><td align="center" width="33%"><a href="docs/screenshots/host-floor.png"><img src="docs/screenshots/host-floor.png" alt="Host stand"></a><br><sub>Host stand</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/display-idle.png"><img src="docs/screenshots/display-idle.png" alt="Customer display"></a><br><sub>Customer display</sub></td></tr></table>

### Staff app

<table><tr><td align="center" width="33%"><a href="docs/screenshots/staff-home.png"><img src="docs/screenshots/staff-home.png" alt="My shifts"></a><br><sub>My shifts</sub></td><td align="center" width="33%"><a href="docs/screenshots/staff-clock.png"><img src="docs/screenshots/staff-clock.png" alt="Clock"></a><br><sub>Clock</sub></td><td align="center" width="33%"><a href="docs/screenshots/staff-requests.png"><img src="docs/screenshots/staff-requests.png" alt="Requests"></a><br><sub>Requests</sub></td></tr></table>

<table><tr><td align="center" width="33%"><a href="docs/screenshots/staff-profile.png"><img src="docs/screenshots/staff-profile.png" alt="Profile"></a><br><sub>Profile</sub></td></tr></table>

### Design gallery

<table><tr><td align="center" width="33%"><a href="docs/screenshots/dev-components.png"><img src="docs/screenshots/dev-components.png" alt="Components and tokens"></a><br><sub>Components and tokens</sub></td></tr></table>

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
| `make seed` / `make seed-history` | Load Demo Bistro. `seed-history` (same as `manage.py seed_demo --history [--days N]`) also replays 28 closed days, never today, through the real services so dashboards have data. |
| | Opt-in and local only; about 13 minutes for 28 days (`--days 7` for a quick fill), and the default seed and e2e database are unchanged. |
| `make migrate` / `make makemigrations` | Django migrations |
