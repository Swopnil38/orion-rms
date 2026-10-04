# ADR 0003: Single PostgreSQL database, shared-schema multi-tenancy with explicit scoping

**Status:** Accepted · **Date:** 2026-10-04

## Context

ORION is assumed to be multi-tenant SaaS (PRD §7). Options were database-per-tenant, schema-per-tenant, or shared schema.

## Decision

Shared schema. Every tenant-owned row carries `organization` (and `location` where relevant). Default managers are not auto-filtered; selectors and views scope explicitly, and the access layer resolves the location from the URL and returns 404 for anything outside the user's memberships. `tests/test_tenant_isolation.py` calls every location-scoped route as another org's owner and requires 404. Postgres RLS is a planned R4 defence-in-depth layer.

## Consequences

Simple migrations and cross-location reporting; isolation depends on discipline that the test suite enforces.
