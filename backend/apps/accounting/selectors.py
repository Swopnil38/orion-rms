"""Reads for accounting sync (FIN-06): connection, mapping, sync log and reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from django.db.models import QuerySet

from apps.core import errors
from apps.core.lookups import get_or_404
from apps.menu import selectors as menu

from . import journal
from .models import AccountingConnection, AccountMapping, JournalSync, SyncLogEntry, SyncStatus

MAX_RECON_DAYS = 31


def connection(org: Any) -> AccountingConnection | None:
    return AccountingConnection.objects.filter(organization=org).first()


def connected_org_ids() -> set[UUID]:
    return set(AccountingConnection.objects.values_list("organization_id", flat=True))


def mappings(org: Any) -> dict[str, AccountMapping]:
    return {m.key: m for m in AccountMapping.objects.filter(organization=org)}


def mappable_keys(org: Any) -> list[tuple[str, str]]:
    """Every ledger key that may be mapped: the fixed ones plus one per menu category."""
    out = list(journal.STATIC_KEYS.items())
    names = sorted({c.name for c in menu.categories(org)})
    out.extend((f"{journal.SALES_PREFIX}{n}", f"Sales: {n}") for n in names)
    return out


def syncs(location: Any) -> QuerySet[JournalSync]:
    return JournalSync.objects.filter(
        organization_id=location.organization_id, location=location
    ).order_by("-business_day")


def get_sync(location: Any, sync_id: UUID | str, *, lock: bool = False) -> JournalSync:
    qs = syncs(location)
    if lock:
        qs = qs.select_for_update()
    return get_or_404(qs, sync_id)


def log_for(sync: JournalSync) -> QuerySet[SyncLogEntry]:
    return SyncLogEntry.objects.filter(sync=sync).order_by("created_at", "id")


def due_retries(now: Any) -> QuerySet[JournalSync]:
    return JournalSync.objects.filter(status=SyncStatus.FAILED, next_attempt_at__lte=now)


def resolve_account(key: str, mapped: dict[str, AccountMapping]) -> AccountMapping | None:
    found = mapped.get(key)
    if found is None and key.startswith(journal.SALES_PREFIX):
        found = mapped.get(journal.SALES_DEFAULT)
    return found


def unmapped_keys(lines: list[journal.Line], mapped: dict[str, AccountMapping]) -> list[str]:
    return sorted({ln.key for ln in lines if resolve_account(ln.key, mapped) is None})


@dataclass
class ReconRow:
    business_day: date
    status: str  # not_synced | pending | failed | blocked | synced
    matched: bool
    orion: dict[str, Any]
    synced: dict[str, Any] | None
    variance: dict[str, int]
    external_id: str


COMPARED = ("net_sales", "tax", "tips", "service_charges", "refunds", "cogs", "debits")


def reconciliation(location: Any, start: date, end: date) -> list[ReconRow]:
    """ORION's figures for each business day next to what was pushed. ``matched`` is true when a
    synced day still equals what the books would say today (a reopened check or a late refund
    shows up as variance)."""
    if end < start:
        raise errors.ValidationError(fields={"end": ["The end is before the start."]})
    if (end - start).days >= MAX_RECON_DAYS:
        raise errors.ValidationError(fields={"end": [f"Pick at most {MAX_RECON_DAYS} days."]})
    by_day = {s.business_day: s for s in syncs(location).filter(business_day__range=(start, end))}
    rows = []
    day = start
    while day <= end:
        live = journal.build(location, day).summary
        sync = by_day.get(day)
        snap = sync.summary if sync and sync.summary else None
        variance = {k: int(live[k]) - int(snap[k]) for k in COMPARED} if snap else {}
        rows.append(
            ReconRow(
                business_day=day,
                status=sync.status if sync else "not_synced",
                matched=bool(
                    sync and sync.status == SyncStatus.SYNCED and not any(variance.values())
                ),
                orion=live,
                synced=snap if sync and sync.status == SyncStatus.SYNCED else None,
                variance=variance if sync and sync.status == SyncStatus.SYNCED else {},
                external_id=sync.external_id if sync else "",
            )
        )
        day += timedelta(days=1)
    return rows
