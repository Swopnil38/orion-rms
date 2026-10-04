# ADR 0002: Next.js App Router over a Vite SPA

**Status:** Accepted · **Date:** 2026-10-04

## Context

The owner allowed Vite or Next.js. ORION has server-rendered pages (manager, guest booking in R3) and client-heavy PWAs (POS, KDS).

## Decision

One Next.js (App Router, TypeScript strict) app serves every surface, with route groups per surface and rewrites that proxy `/api/v1/*` to Django.

## Consequences

One router and build for all surfaces; same-origin API access (see ADR 0004). Next.js 16 renamed `middleware` to `proxy`; ORION uses neither yet.
