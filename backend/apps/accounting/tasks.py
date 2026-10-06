from __future__ import annotations

from celery import shared_task

from . import ledger_services, services


@shared_task(acks_late=True)
def sync_closed_days() -> int:
    """Beat: push yesterday's journal entry per connected location and retry failed pushes.

    Idempotent: a synced day is never pushed again, and the provider receives the same
    reference on every attempt."""
    return services.run_scheduled()


@shared_task(acks_late=True)
def post_closed_days() -> int:
    """Beat: book newly closed business days into the in-house ledger (FIN-06).

    Idempotent: each day has one entry under the reference ``day:<location>:<date>``, so a
    retry, a second worker or a redelivered task posts nothing twice."""
    return ledger_services.post_closed_days()


@shared_task(acks_late=True)
def post_missing_expenses() -> int:
    """Beat: book operating expenses whose ledger entry is missing (idempotent)."""
    return ledger_services.post_missing_expenses()
