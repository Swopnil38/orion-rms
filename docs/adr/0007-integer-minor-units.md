# ADR 0007: Integer minor units for money

**Status:** Accepted · **Date:** 2026-10-04

## Context

Floating point cannot represent cents exactly, and rounding must be predictable.

## Decision

Money is stored as `MoneyField` (BigInteger minor units) with the currency taken from the location. Arithmetic uses `Decimal` transiently and rounds half-up per line (`core.money.round_half_up`). The API returns `{amount, currency}`. Floats are rejected at the field level.

## Consequences

No rounding drift; every total is recomputed server-side.
