from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(acks_late=True)
def sync_closed_days() -> int:
    """Beat: push yesterday's journal entry per connected location and retry failed pushes.

    Idempotent: a synced day is never pushed again, and the provider receives the same
    reference on every attempt."""
    return services.run_scheduled()
