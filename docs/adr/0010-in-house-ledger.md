# ADR 0010: In-house double-entry ledger; finance feeds it through events

**Status:** Accepted · **Date:** 2026-10-06

## Context

FIN-06 planned a QuickBooks/Xero sync as the way to keep books. The owner decided ORION keeps its own accounting; the external sync becomes an optional export.

## Decision

The ledger lives in `apps/accounting`, beside the sync, as append-only `JournalEntry`/`JournalLine` rows over a per-organization `Account` chart, with a per-location `PeriodLock`. Entries balance (service, check constraints, deferred DB trigger) and carry a per-location unique `reference` as idempotency key.

`accounting` is the top layer, so it may read `finance`, `reporting` and the rest through selectors. `finance` (lower) cannot import it, so expenses reach the ledger by domain events (`finance.events.ExpenseSaved`, `ExpenseVoided`) that `accounting.handlers` subscribes to, with an idempotent catch-up task. No import-linter contract changed.

## Consequences

Books exist without any external account. Reports are exact sums over the ledger. Event handlers are best effort after commit, so a beat task repairs missed expense postings. Year-end close, payables and bank reconciliation are not part of this decision.
