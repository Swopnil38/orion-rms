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

## Develop

| Command | Does |
|---|---|
| `make check` | Everything CI runs: backend lint, format, mypy, import boundaries, tests; frontend lint, format, types, tests; schema drift and missing migrations |
| `make test-be` / `make test-fe` | Backend (pytest) / frontend (Vitest) tests |
| `make e2e` | Playwright journeys against a running stack. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE` to use a preinstalled Chromium |
| `make schema` | Regenerate `backend/openapi.yaml` and the frontend API types after API changes |
| `make migrate` / `make makemigrations` | Django migrations |
