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


# --- In-house ledger (FIN-06) --------------------------------------------------------------------
#
# Double-entry books kept inside ORION. The QuickBooks / Xero sync above is an optional export
# of the same daily journal. Ledger rows are append-only: a mistake is fixed by a reversing
# entry, never an edit.


class AccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    EXPENSE = "expense", "Expense"


class Account(TenantModel):
    """One account in the organization's chart of accounts."""

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=10, choices=AccountType.choices)
    # The ledger key (journal.STATIC_KEYS, ``sales:<category>``, ``expense:<category>``) that
    # auto-posting resolves to this account. Blank for accounts only used by hand.
    system_key = models.CharField(max_length=140, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "code"], name="account_code_unique"),
            models.UniqueConstraint(
                fields=["organization", "system_key"],
                condition=~models.Q(system_key=""),
                name="account_system_key_unique",
            ),
        ]


class EntrySource(models.TextChoices):
    DAILY_SALES = "daily_sales", "Daily sales"
    EXPENSE = "expense", "Operating expense"
    MANUAL = "manual", "Manual entry"
    REVERSAL = "reversal", "Reversal"


class JournalEntry(LocationModel, AppendOnlyModel):
    """A balanced set of lines posted to one location on one business day."""

    entry_date = models.DateField(db_index=True)  # the business day it belongs to
    source = models.CharField(max_length=12, choices=EntrySource.choices)
    reference = models.CharField(max_length=200)  # idempotency key, unique per location
    source_ref = models.CharField(max_length=64, blank=True, default="", db_index=True)
    memo = models.CharField(max_length=300, blank=True)
    total = MoneyField()  # sum of debits (== sum of credits)
    reverses = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by"
    )

    class Meta:
        indexes = [models.Index(fields=["location", "entry_date"])]
        constraints = [
            models.UniqueConstraint(
                fields=["location", "reference"], name="journalentry_reference_unique"
            ),
            models.CheckConstraint(condition=models.Q(total__gt=0), name="journalentry_total_pos"),
        ]


class JournalLine(LocationModel, AppendOnlyModel):
    """One debit or one credit. Exactly one side is positive."""

    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    debit = MoneyField(default=0)
    credit = MoneyField(default=0)
    memo = models.CharField(max_length=300, blank=True)

    class Meta:
        indexes = [models.Index(fields=["account", "entry"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(debit__gte=0, credit__gte=0), name="journalline_not_negative"
            ),
            models.CheckConstraint(
                condition=(models.Q(debit__gt=0, credit=0) | models.Q(debit=0, credit__gt=0)),
                name="journalline_one_side",
            ),
        ]


class PeriodLock(LocationModel):
    """Nothing may be posted on or before ``locked_through`` at this location."""

    locked_through = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location"], name="periodlock_one_per_location")
        ]
