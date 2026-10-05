"""Printers and the print queue (INT-04, POS-07)."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.crypto import keyed_digest
from apps.integrations.printing.escpos import WIDTHS
from apps.kitchen import selectors as kitchen
from apps.payments import receipts

from . import render, selectors
from .models import JobKind, JobStatus, Printer, PrinterDriver, PrinterKind, PrintJob

MAX_ATTEMPTS = 5
LEASE = timedelta(seconds=60)
BACKOFF = (10, 30, 120, 600)  # seconds before attempt 2, 3, 4, 5
# A job for a browser-driven printer waits this long before the bridge may take it, so the
# browser that queued it can claim it first and the paper never prints twice.
BROWSER_GRACE = timedelta(seconds=20)
_HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,100}[A-Za-z0-9])?(:\d{1,5})?$")


def _audit(printer: Printer, actor: Any, action: str, **after: Any) -> None:
    audit.record(
        organization_id=printer.organization_id,
        location_id=printer.location_id,
        actor_id=getattr(actor, "pk", None),
        action=action,
        object_type="printer",
        object_id=str(printer.id),
        after={"name": printer.name, **after},
    )


def _new_token() -> tuple[str, str, str]:
    prefix = secrets.token_hex(4)
    plaintext = f"ob_{prefix}_{secrets.token_urlsafe(32)}"
    return plaintext, prefix, keyed_digest(plaintext, purpose=selectors.TOKEN_PURPOSE)


def _validated(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    if "name" in out:
        out["name"] = str(out["name"]).strip()
        if not out["name"]:
            raise errors.ValidationError(fields={"name": ["Give the printer a name."]})
    if "width" in out and out["width"] not in WIDTHS:
        raise errors.ValidationError(
            fields={"width": [f"Use {', '.join(map(str, WIDTHS))} characters."]}
        )
    if "kind" in out and out["kind"] not in PrinterKind.values:
        raise errors.ValidationError(fields={"kind": ["Unknown printer type."]})
    if "driver" in out and out["driver"] not in PrinterDriver.values:
        raise errors.ValidationError(fields={"driver": ["Unknown printer driver."]})
    if "host" in out:
        out["host"] = str(out["host"]).strip()
        if out["host"] and not _HOST.match(out["host"]):
            raise errors.ValidationError(
                fields={"host": ["Use the printer's address, like 192.168.1.50."]}
            )
    return out


def _check_driver(*, driver: str, host: str) -> None:
    if driver != PrinterDriver.BRIDGE and not host:
        raise errors.ValidationError(fields={"host": ["Enter the printer's address."]})


@transaction.atomic
def create_printer(*, location: Any, data: dict[str, Any], actor: Any) -> tuple[Printer, str]:
    """Create a printer. The bridge token is returned once and only its hash is stored."""
    data = _validated(data)
    _check_driver(driver=data.get("driver", PrinterDriver.BRIDGE), host=data.get("host", ""))
    plaintext, prefix, digest = _new_token()
    try:
        with transaction.atomic():
            printer = Printer.objects.create(
                organization_id=location.organization_id,
                location=location,
                created_by=actor if getattr(actor, "pk", None) else None,
                token_prefix=prefix,
                token_hash=digest,
                **data,
            )
    except IntegrityError:
        raise errors.Conflict(
            "A printer with this name already exists here.", code="printer_name_taken"
        ) from None
    _audit(printer, actor, "printing.printer_created", kind=printer.kind)
    return printer, plaintext


@transaction.atomic
def update_printer(*, printer: Printer, data: dict[str, Any], actor: Any) -> Printer:
    printer = Printer.objects.select_for_update().get(pk=printer.pk)
    data = _validated(data)
    data.pop("kind", None)  # a receipt printer does not become a kitchen printer
    _check_driver(driver=data.get("driver", printer.driver), host=data.get("host", printer.host))
    for field, value in data.items():
        setattr(printer, field, value)
    try:
        with transaction.atomic():
            printer.save()
    except IntegrityError:
        raise errors.Conflict(
            "A printer with this name already exists here.", code="printer_name_taken"
        ) from None
    _audit(printer, actor, "printing.printer_updated", fields=sorted(data))
    return printer


@transaction.atomic
def rotate_token(*, printer: Printer, actor: Any) -> tuple[Printer, str]:
    """Replace the bridge token; the old one stops working at once."""
    printer = Printer.objects.select_for_update().get(pk=printer.pk)
    plaintext, prefix, digest = _new_token()
    printer.token_prefix = prefix
    printer.token_hash = digest
    printer.save(update_fields=["token_prefix", "token_hash", "updated_at"])
    _audit(printer, actor, "printing.token_rotated")
    return printer, plaintext


# --- Enqueue -------------------------------------------------------------------------------------


def _enqueue(
    *,
    printer: Printer,
    kind: str,
    data: bytes,
    ref_id: UUID | None,
    label: str,
    dedupe_key: str,
    actor: Any,
) -> PrintJob:
    if not printer.is_active:
        raise errors.BusinessRuleViolation("This printer is switched off.", code="printer_inactive")
    if dedupe_key:
        existing = PrintJob.objects.filter(printer=printer, dedupe_key=dedupe_key).first()
        if existing is not None:
            return existing  # replay: never print twice
    try:
        with transaction.atomic():
            return PrintJob.objects.create(
                organization_id=printer.organization_id,
                location_id=printer.location_id,
                printer=printer,
                kind=kind,
                data=data,
                ref_id=ref_id,
                label=label[:80],
                dedupe_key=dedupe_key,
                available_at=timezone.now()
                + (BROWSER_GRACE if printer.driver != PrinterDriver.BRIDGE else timedelta()),
                created_by=actor if getattr(actor, "pk", None) else None,
            )
    except IntegrityError:
        return PrintJob.objects.get(printer=printer, dedupe_key=dedupe_key)


def _resolve(
    location: Any, printer_id: UUID | str | None, kind: str, station_id: UUID | None = None
) -> Printer:
    if printer_id:
        printer = selectors.get_printer(location, printer_id)
        if printer.kind != kind:
            raise errors.ValidationError(fields={"printer_id": ["This is the wrong printer type."]})
        return printer
    default = selectors.default_printer(location, kind, station_id=station_id)
    if default is None:
        raise errors.BusinessRuleViolation(
            "No printer is set up for this. Add one under Settings, Printers.",
            code="no_printer",
        )
    return default


def enqueue_receipt(
    *,
    location: Any,
    check_id: UUID | str,
    actor: Any,
    printer_id: UUID | str | None = None,
    open_drawer: bool | None = None,
    dedupe_key: str = "",
) -> PrintJob:
    """Queue a guest receipt. The drawer kicks when the printer is set to and the check has a
    cash payment, unless the caller says otherwise."""
    printer = _resolve(location, printer_id, PrinterKind.RECEIPT)
    data = receipts.receipt_data(location, check_id)
    if open_drawer is None:
        open_drawer = printer.opens_drawer and any(p["tender"] == "cash" for p in data["payments"])
    payload = render.render_receipt(
        data, width=printer.width, timezone=location.timezone, open_drawer=open_drawer
    )
    return _enqueue(
        printer=printer,
        kind=JobKind.RECEIPT,
        data=payload,
        ref_id=UUID(data["check_id"]),
        label=f"Check #{data['number']}",
        dedupe_key=dedupe_key,
        actor=actor,
    )


def enqueue_chit(
    *,
    location: Any,
    ticket_id: UUID | str,
    actor: Any,
    printer_id: UUID | str | None = None,
    dedupe_key: str = "",
) -> PrintJob:
    """Queue a kitchen chit for a ticket (the fallback when a KDS screen is offline)."""
    ticket = kitchen.get_ticket(location, ticket_id)
    printer = _resolve(location, printer_id, PrinterKind.KITCHEN, station_id=ticket.station_id)
    payload = render.render_chit(ticket, width=printer.width, timezone=location.timezone)
    return _enqueue(
        printer=printer,
        kind=JobKind.CHIT,
        data=payload,
        ref_id=ticket.id,
        label=f"Check #{ticket.check_number} {ticket.station.name}",
        dedupe_key=dedupe_key,
        actor=actor,
    )


def enqueue_test(*, printer: Printer, actor: Any) -> PrintJob:
    return _enqueue(
        printer=printer,
        kind=JobKind.TEST,
        data=render.render_test(printer.name, width=printer.width),
        ref_id=None,
        label="Test page",
        dedupe_key="",
        actor=actor,
    )


# --- Bridge side: claim and report ---------------------------------------------------------------


@transaction.atomic
def claim_jobs(*, printer: Printer, limit: int = 5, now: datetime | None = None) -> list[PrintJob]:
    """Lease the oldest waiting jobs to the bridge. A job whose lease ran out (the bridge died
    mid-print) is offered again, up to ``MAX_ATTEMPTS`` attempts in all."""
    now = now or timezone.now()
    Printer.objects.filter(pk=printer.pk).update(last_seen_at=now)
    rows = list(
        PrintJob.objects.select_for_update(skip_locked=True)
        .filter(printer=printer, available_at__lte=now)
        .filter(Q(status=JobStatus.QUEUED) | Q(status=JobStatus.CLAIMED, lease_until__lt=now))
        .order_by("created_at")[: max(1, min(limit, 20))]
    )
    claimed: list[PrintJob] = []
    for job in rows:
        if job.attempts >= MAX_ATTEMPTS:
            job.status = JobStatus.DEAD
            job.last_error = job.last_error or "The bridge never confirmed this job."
            job.save(update_fields=["status", "last_error", "updated_at"])
            continue
        job.status = JobStatus.CLAIMED
        job.attempts += 1
        job.lease_until = now + LEASE
        job.save(update_fields=["status", "attempts", "lease_until", "updated_at"])
        claimed.append(job)
    return claimed


@transaction.atomic
def report_result(
    *,
    printer: Printer,
    job_id: UUID | str,
    ok: bool,
    error: str = "",
    now: datetime | None = None,
) -> PrintJob:
    """The bridge's answer. Safe to repeat: a finished job stays finished."""
    now = now or timezone.now()
    try:
        key = job_id if isinstance(job_id, UUID) else UUID(str(job_id))
    except ValueError:
        raise errors.NotFound() from None
    job = PrintJob.objects.select_for_update().filter(pk=key, printer=printer).first()
    if job is None:
        raise errors.NotFound()
    if job.status == JobStatus.DONE:
        return job
    if ok:
        # Even a late success counts: the paper came out.
        job.status = JobStatus.DONE
        job.printed_at = now
        job.last_error = ""
        job.lease_until = None
    elif job.status == JobStatus.CLAIMED:
        job.last_error = error[:300]
        job.lease_until = None
        if job.attempts >= MAX_ATTEMPTS:
            job.status = JobStatus.DEAD
        else:
            job.status = JobStatus.QUEUED
            job.available_at = now + timedelta(seconds=BACKOFF[min(job.attempts, 4) - 1])
    job.save()
    return job


# --- Browser side: the POS/KDS prints with the printer's own HTTP API ----------------------------


@transaction.atomic
def claim_for_browser(
    *, location: Any, job_id: UUID | str, now: datetime | None = None
) -> PrintJob:
    """Lease one job to the browser that queued it. Only for printers with a browser driver; the
    lease keeps the bridge away while the browser prints. A finished job is refused and a job
    someone else is printing right now is a conflict."""
    now = now or timezone.now()
    found = selectors.get_job(location, job_id)
    job = PrintJob.objects.select_for_update().select_related("printer").get(pk=found.pk)
    if job.printer.driver == PrinterDriver.BRIDGE or not job.printer.host:
        raise errors.BusinessRuleViolation(
            "This printer prints through the bridge.", code="printer_not_browser"
        )
    if job.status in (JobStatus.DONE, JobStatus.DEAD):
        raise errors.InvalidTransition("This print job is already finished.")
    if job.status == JobStatus.CLAIMED and job.lease_until and job.lease_until > now:
        raise errors.Conflict("This print job is being printed.", code="job_leased")
    job.status = JobStatus.CLAIMED
    job.attempts += 1
    job.lease_until = now + LEASE
    job.save(update_fields=["status", "attempts", "lease_until", "updated_at"])
    return job


@transaction.atomic
def report_browser_result(
    *,
    location: Any,
    job_id: UUID | str,
    ok: bool,
    error: str = "",
    now: datetime | None = None,
) -> PrintJob:
    """The browser's answer. Success is final. Failure hands the job straight to the bridge
    (no backoff: the browser could not reach the printer, the bridge may)."""
    now = now or timezone.now()
    found = selectors.get_job(location, job_id)
    job = PrintJob.objects.select_for_update().get(pk=found.pk)
    if job.status == JobStatus.DONE:
        return job
    if ok:
        job.status = JobStatus.DONE
        job.printed_at = now
        job.last_error = ""
    elif job.status == JobStatus.CLAIMED:
        job.last_error = error[:300]
        if job.attempts >= MAX_ATTEMPTS:
            job.status = JobStatus.DEAD
        else:
            job.status = JobStatus.QUEUED
            job.available_at = now
    job.lease_until = None
    job.save()
    return job


@transaction.atomic
def retry_job(*, job: PrintJob, actor: Any) -> PrintJob:
    """Put a failed job back in the queue for another round of attempts."""
    job = PrintJob.objects.select_for_update().select_related("printer").get(pk=job.pk)
    if job.status != JobStatus.DEAD:
        raise errors.InvalidTransition("Only a failed print job can be retried.")
    job.status = JobStatus.QUEUED
    job.attempts = 0
    job.available_at = timezone.now()
    job.last_error = ""
    job.save()
    _audit(job.printer, actor, "printing.job_retried", job_id=str(job.id))
    return job
