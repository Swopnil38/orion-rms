# ADR 0008: Intelligence starts rule-based; ML requires a backtest ADR

**Status:** Accepted · **Date:** 2026-10-04

## Context

Bad recommendations erode trust quickly, and early tenants have little data.

## Decision

Each intelligence domain (ATLAS, NEXUS, HOST, SAGE, VANGUARD, PULSE, VAULT) ships a rule-based or statistical v1 that produces explained `Recommendation`s for a human to approve. Switching a domain to ML needs an ADR with a backtest on held-out data showing improvement.

## Consequences

Predictable, explainable outputs first; ML only where it demonstrably helps.
