# ORION developer commands (CLAUDE.md §5). Run `make check` before every push.
SHELL := /bin/bash
.DEFAULT_GOAL := help

BE := cd backend &&
FE := cd frontend &&
COMPOSE := docker compose

.PHONY: screens help up up-codespaces seed-codespaces down logs seed seed-history migrate makemigrations schema schema-check \
        check check-be check-fe test-be test-fe lint-be lint-fe e2e install

help: ## List commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## Install backend and frontend dependencies
	$(BE) uv sync
	$(FE) pnpm install --frozen-lockfile

up: ## Start the Docker Compose stack
	$(COMPOSE) up -d --build --wait

up-codespaces: ## Start the stack where containers cannot reach each other (GitHub Codespaces)
	$(COMPOSE) -f docker-compose.yml -f docker-compose.codespaces.yml up -d --build --wait

seed-codespaces: ## Load the Demo Bistro data inside the running backend container
	$(COMPOSE) exec backend python manage.py seed_demo

down: ## Stop the Docker Compose stack
	$(COMPOSE) down

logs: ## Follow stack logs
	$(COMPOSE) logs -f

seed: ## Load the Demo Bistro data (local only)
	$(BE) uv run python manage.py seed_demo

seed-history: seed ## Also replay 28 days of closed trading for dashboards (local only, minutes)
	$(BE) uv run python manage.py seed_demo --history

migrate: ## Apply Django migrations
	$(BE) uv run python manage.py migrate

makemigrations: ## Create Django migrations
	$(BE) uv run python manage.py makemigrations

schema: ## Regenerate OpenAPI and frontend API types
	$(BE) uv run python manage.py spectacular --file openapi.yaml --validate --fail-on-warn
	$(FE) pnpm -s schema

schema-check: ## Fail if the committed OpenAPI schema or frontend types are stale
	$(BE) uv run python manage.py spectacular --file /tmp/orion-openapi.yaml --validate --fail-on-warn
	diff -u backend/openapi.yaml /tmp/orion-openapi.yaml || (echo "openapi.yaml is stale: run 'make schema'" && exit 1)
	$(FE) pnpm -s exec openapi-typescript ../backend/openapi.yaml -o /tmp/orion-schema.d.ts >/dev/null
	diff -u frontend/src/lib/api/schema.d.ts /tmp/orion-schema.d.ts || (echo "schema.d.ts is stale: run 'make schema'" && exit 1)
	$(BE) uv run python manage.py makemigrations --check --dry-run >/dev/null || (echo "Missing migrations: run 'make makemigrations'" && exit 1)

lint-be: ## Backend lint, format check, types and import boundaries
	$(BE) uv run ruff check .
	$(BE) uv run ruff format --check .
	$(BE) uv run mypy .
	$(BE) uv run lint-imports

test-be: ## Backend tests
	$(BE) uv run pytest

lint-fe: ## Frontend lint, format check and types
	$(FE) pnpm -s lint
	$(FE) pnpm -s format:check
	$(FE) pnpm -s typecheck

test-fe: ## Frontend unit tests
	$(FE) pnpm -s test

check-be: lint-be test-be
check-fe: lint-fe test-fe

check: check-be check-fe schema-check ## Everything CI runs before a merge

screens: ## Regenerate the README screenshots in docs/screenshots (stack running and seeded)
	$(FE) pnpm -s screens

e2e: ## Playwright journeys against a running stack (make up && make seed first)
	$(FE) pnpm -s e2e
