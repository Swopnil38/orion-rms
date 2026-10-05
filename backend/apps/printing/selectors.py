"""Reads for printing. Everything but ``printer_by_token`` (the bridge's own lookup) is scoped
to a location."""

from __future__ import annotations

import hmac
from typing import Any
from uuid import UUID

from django.db.models import QuerySet

from apps.core.crypto import keyed_digest
from apps.core.lookups import get_or_404

from .models import Printer, PrinterKind, PrintJob

TOKEN_PURPOSE = "print-bridge"  # noqa: S105 (a key-derivation label, not a password)


def printers(location: Any) -> QuerySet[Printer]:
    return Printer.objects.for_location(location)


def get_printer(location: Any, printer_id: UUID | str) -> Printer:
    return get_or_404(printers(location), printer_id)


def printer_by_token(raw: str) -> Printer | None:
    """The active printer a bridge token belongs to (constant-time compare of the digest)."""
    if not raw.startswith("ob_") or len(raw) > 128:
        return None
    digest = keyed_digest(raw, purpose=TOKEN_PURPOSE)
    printer = Printer.objects.filter(token_hash=digest, is_active=True).first()
    if printer is None or not hmac.compare_digest(printer.token_hash, digest):
        return None
    return printer


def default_printer(location: Any, kind: str, *, station_id: UUID | None = None) -> Printer | None:
    """The printer a job of this kind goes to when the caller names none. A kitchen chit prefers
    the printer assigned to its station over one that takes every station."""
    qs = printers(location).filter(kind=kind, is_active=True)
    if kind == PrinterKind.KITCHEN and station_id is not None:
        assigned = qs.filter(station_id=station_id).first()
        if assigned is not None:
            return assigned
        qs = qs.filter(station_id__isnull=True)
    return qs.first()


def jobs(
    location: Any, *, status: str | None = None, printer_id: UUID | str | None = None
) -> QuerySet[PrintJob]:
    qs = PrintJob.objects.for_location(location).select_related("printer")
    if status:
        qs = qs.filter(status=status)
    if printer_id:
        qs = qs.filter(printer_id=printer_id)
    return qs.order_by("-created_at")


def get_job(location: Any, job_id: UUID | str) -> PrintJob:
    return get_or_404(jobs(location), job_id)


def queue_depths(location: Any) -> dict[UUID, int]:
    """Unprinted jobs per printer, for the printer list."""
    out: dict[UUID, int] = {}
    for printer_id in (
        PrintJob.objects.for_location(location)
        .filter(status__in=["queued", "claimed"])
        .values_list("printer_id", flat=True)
    ):
        out[printer_id] = out.get(printer_id, 0) + 1
    return out
