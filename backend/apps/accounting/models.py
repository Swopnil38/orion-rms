"""Accounting sync (FIN-06 / INT-08): QuickBooks Online or Xero, one connection per organization.

OAuth tokens are encrypted at rest (``core.crypto``). A ``JournalSync`` is one closed business
day of one location, pushed once under a stable reference; ``SyncLogEntry`` is the append-only
history of every build and push attempt.
"""

from django.db import models

from apps.core.models import AppendOnlyModel, LocationModel, TenantModel
from apps.core.money import MoneyField


class Provider(models.TextChoices):
    QBO = "qbo", "QuickBooks Online"
    XERO = "xero", "Xero"


class AccountingConnection(TenantModel):
    provider = models.CharField(max_length=8, choices=Provider.choices)
    tenant_id = models.CharField(max_length=120)  # QuickBooks realm id / Xero tenant id
    access_token_encrypted = models.TextField()
    refresh_token_encrypted = models.TextField()
    token_expires_at = models.DateTimeField()
    needs_reauth = models.BooleanField(default=False)
    connected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organization"], name="accountingconnection_one_per_org"
            )
        ]


class AccountMapping(TenantModel):
    """Maps an ORION ledger key (``tender:card``, ``sales:Mains``, ``tax`` ...) to an account in
    the connected chart of accounts."""

    key = models.CharField(max_length=140)
    account_id = models.CharField(max_length=120)
    account_name = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "key"], name="accountmapping_unique")
        ]


class SyncStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SYNCED = "synced", "Synced"
    FAILED = "failed", "Failed"
    BLOCKED = "blocked", "Blocked: accounts not mapped"


class JournalSync(LocationModel):
    business_day = models.DateField(db_index=True)
    provider = models.CharField(max_length=8, choices=Provider.choices)
    reference = models.CharField(max_length=120)  # the idempotency key sent to the provider
    status = models.CharField(max_length=8, choices=SyncStatus.choices, default=SyncStatus.PENDING)
    lines = models.JSONField(default=list)  # the journal as built (account key, debit, credit)
    summary = models.JSONField(default=dict)  # totals the entry was built from
    debit_total = MoneyField(default=0)
    credit_total = MoneyField(default=0)
    external_id = models.CharField(max_length=120, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "business_day"], name="journalsync_unique")
        ]


class SyncLogEntry(LocationModel, AppendOnlyModel):
    sync = models.ForeignKey(JournalSync, on_delete=models.PROTECT, related_name="+")
    event = models.CharField(max_length=16)  # build | push | refresh | blocked
    ok = models.BooleanField()
    message = models.CharField(max_length=300, blank=True)
    attempt = models.PositiveIntegerField(default=0)
