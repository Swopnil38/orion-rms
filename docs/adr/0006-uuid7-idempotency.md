# ADR 0006: UUIDv7 IDs and idempotency keys to support offline POS

**Status:** Accepted · **Date:** 2026-10-04

## Context

The POS must keep taking orders offline and sync later without duplicates (POS-09).

## Decision

Primary keys are UUIDv7 (time-sortable, client-generatable). Unsafe requests may carry `Idempotency-Key`; views that create money or order records require it. The middleware stores the first response per (scope, key) in `core_idempotency` and replays it.

## Consequences

Offline clients can create IDs and retry safely. Keys are kept 48 hours; a beat task purges older ones.
