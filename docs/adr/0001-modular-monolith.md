# ADR 0001: Modular monolith (Django) instead of microservices

**Status:** Accepted · **Date:** 2026-10-04

## Context

The v1.0 PRD proposed Node/FastAPI microservices on Kafka and CockroachDB. ORION is built by Claude Code agents, not a 23-person team, and its core flows (send an order, deplete stock, take payment) need transactional integrity across domains.

## Decision

One Django project split into bounded apps under `backend/apps/`, one PostgreSQL database, one deploy unit. Boundaries are enforced in code: apps talk through `services`, `selectors` and events, never each other's models (import-linter layers contract plus `tests/test_boundaries.py`).

## Consequences

Cross-domain writes are one database transaction. The whole system fits in an agent's context. A domain can still be extracted later, which requires its own ADR.
