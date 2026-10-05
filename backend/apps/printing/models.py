"""Network ESC/POS printers and their print queue (INT-04, POS-07).

ORION never opens a connection to a printer. A job is rendered to ESC/POS bytes on the server
and queued; a small bridge on the restaurant network pulls the jobs of one printer with that
printer's token and writes them to the printer (``docs/print-bridge.md``).
"""

from __future__ import annotations

from django.db import models

from apps.core.models import LocationModel


class PrinterKind(models.TextChoices):
    RECEIPT = "receipt", "Receipt printer"
    KITCHEN = "kitchen", "Kitchen printer"


class PrinterDriver(models.TextChoices):
    """How a job reaches the paper. ``bridge``: only the on-site bridge pulls it. The others are
    the printer's own HTTP print API, called from the POS/KDS browser (``lib/print``); the bridge
    still picks the job up if the browser could not deliver it."""

    BRIDGE = "bridge", "Print bridge (raw port 9100)"
    EPSON_EPOS = "epson_epos", "Epson ePOS-Print (browser)"
    STAR_WEBPRNT = "star_webprnt", "Star WebPRNT (browser)"


class Printer(LocationModel):
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=8, choices=PrinterKind.choices)
    # Characters per line: 32 (58 mm paper), 42 or 48 (80 mm paper).
    width = models.PositiveSmallIntegerField(default=42)
    # A kitchen printer prints the chits of one KDS station (the fallback for an offline screen);
    # empty means every station.
    station_id = models.UUIDField(null=True, blank=True)
    driver = models.CharField(
        max_length=14, choices=PrinterDriver.choices, default=PrinterDriver.BRIDGE
    )
    # LAN address the browser uses for the HTTP drivers ("192.168.1.50" or "192.168.1.50:8080").
    host = models.CharField(max_length=120, blank=True)
    use_https = models.BooleanField(default=False)
    opens_drawer = models.BooleanField(default=False)  # kick the cash drawer with a cash receipt
    is_active = models.BooleanField(default=True)
    # The bridge's credential. Only a keyed hash is stored; the plaintext is shown once.
    token_prefix = models.CharField(max_length=8, blank=True)
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "name"], name="printer_name_unique")
        ]
        ordering = ["name"]


class JobKind(models.TextChoices):
    RECEIPT = "receipt", "Receipt"
    CHIT = "chit", "Kitchen chit"
    TEST = "test", "Test page"


class JobStatus(models.TextChoices):
    QUEUED = "queued", "Waiting"
    CLAIMED = "claimed", "With the bridge"
    DONE = "done", "Printed"
    DEAD = "dead", "Failed"


class PrintJob(LocationModel):
    printer = models.ForeignKey(Printer, on_delete=models.CASCADE, related_name="jobs")
    kind = models.CharField(max_length=8, choices=JobKind.choices)
    status = models.CharField(max_length=8, choices=JobStatus.choices, default=JobStatus.QUEUED)
    data = models.BinaryField()  # ESC/POS bytes, ready to send
    # What it prints: a check id for a receipt, a ticket id for a chit. Reference only.
    ref_id = models.UUIDField(null=True, blank=True)
    label = models.CharField(max_length=80, blank=True)
    # Caller-supplied replay key: the same key for the same printer never prints twice.
    dedupe_key = models.CharField(max_length=120, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)
    printed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["printer", "dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="printjob_dedupe_unique",
            )
        ]
        indexes = [models.Index(fields=["printer", "status", "available_at"])]
        ordering = ["created_at"]
