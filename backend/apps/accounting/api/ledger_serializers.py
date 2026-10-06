"""Serializers for the in-house ledger API. Money is integer minor units; ``currency`` is the
location's ISO code."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from ..models import AccountType, EntrySource

MONEY = "Minor units"


class LedgerAccountSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    type = serializers.ChoiceField(choices=AccountType.choices)
    system_key = serializers.CharField(allow_blank=True)
    is_active = serializers.BooleanField()


class LedgerAccountCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=120)
    type = serializers.ChoiceField(choices=AccountType.choices)
    system_key = serializers.CharField(max_length=140, required=False, allow_blank=True, default="")


class LedgerAccountPatchSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    is_active = serializers.BooleanField(required=False)


class LedgerEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField()
    entry_date = serializers.DateField()
    source = serializers.ChoiceField(choices=EntrySource.choices)  # type: ignore[assignment]
    reference = serializers.CharField()
    memo = serializers.CharField(allow_blank=True)
    total = serializers.IntegerField(help_text=MONEY)
    currency = serializers.CharField()
    line_count = serializers.IntegerField()
    reverses_id = serializers.UUIDField(allow_null=True)
    is_reversed = serializers.BooleanField()
    created_at = serializers.DateTimeField()
    created_by_id = serializers.IntegerField(allow_null=True)


class LedgerEntryLineSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    account_id = serializers.UUIDField()
    account_code = serializers.CharField()
    account_name = serializers.CharField()
    debit = serializers.IntegerField(help_text=MONEY)
    credit = serializers.IntegerField(help_text=MONEY)
    memo = serializers.CharField(allow_blank=True)


class LedgerEntryDetailSerializer(LedgerEntrySerializer):
    reversed_by_id = serializers.UUIDField(allow_null=True)
    lines = LedgerEntryLineSerializer(many=True)


class LedgerEntryPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = LedgerEntrySerializer(many=True)


class LedgerLineWriteSerializer(serializers.Serializer):
    account_id = serializers.UUIDField()
    debit = serializers.IntegerField(min_value=0, default=0, help_text=MONEY)
    credit = serializers.IntegerField(min_value=0, default=0, help_text=MONEY)
    memo = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class LedgerManualEntryWriteSerializer(serializers.Serializer):
    entry_date = serializers.DateField()
    memo = serializers.CharField(max_length=300)
    reference = serializers.CharField(max_length=200, required=False, allow_blank=True)
    lines = serializers.ListField(child=LedgerLineWriteSerializer(), min_length=2, max_length=200)


class LedgerReverseWriteSerializer(serializers.Serializer):
    memo = serializers.CharField(max_length=250)
    entry_date = serializers.DateField(required=False)


class LedgerPostDayWriteSerializer(serializers.Serializer):
    business_day = serializers.DateField()


class LedgerPostDaySerializer(serializers.Serializer):
    business_day = serializers.DateField()
    posted = serializers.BooleanField(help_text="False when the day had nothing to book")
    entry = LedgerEntrySerializer(allow_null=True)


class LedgerPeriodSerializer(serializers.Serializer):
    locked_through = serializers.DateField(allow_null=True)


class LedgerLockWriteSerializer(serializers.Serializer):
    through = serializers.DateField()


class LedgerUnlockWriteSerializer(serializers.Serializer):
    through = serializers.DateField(required=False, allow_null=True)


# --- Reports -------------------------------------------------------------------------------------


class LedgerTrialBalanceRowSerializer(serializers.Serializer):
    account_id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    type = serializers.ChoiceField(choices=AccountType.choices)
    debit = serializers.IntegerField(help_text=MONEY)
    credit = serializers.IntegerField(help_text=MONEY)


class LedgerTrialBalanceSerializer(serializers.Serializer):
    as_of = serializers.DateField()
    currency = serializers.CharField()
    rows = LedgerTrialBalanceRowSerializer(many=True)
    total_debit = serializers.IntegerField(help_text=MONEY)
    total_credit = serializers.IntegerField(help_text=MONEY)
    balanced = serializers.BooleanField()


class LedgerAmountRowSerializer(serializers.Serializer):
    account_id = serializers.UUIDField()
    code = serializers.CharField()
    name = serializers.CharField()
    amount = serializers.IntegerField(help_text=MONEY)


class LedgerProfitLossSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    currency = serializers.CharField()
    revenue = LedgerAmountRowSerializer(many=True)
    total_revenue = serializers.IntegerField(help_text=MONEY)
    cogs = LedgerAmountRowSerializer(many=True)
    total_cogs = serializers.IntegerField(help_text=MONEY)
    gross_profit = serializers.IntegerField(help_text=MONEY)
    expenses = LedgerAmountRowSerializer(many=True)
    total_expenses = serializers.IntegerField(help_text=MONEY)
    net_income = serializers.IntegerField(help_text=MONEY)


class LedgerBalanceSheetSerializer(serializers.Serializer):
    as_of = serializers.DateField()
    currency = serializers.CharField()
    assets = LedgerAmountRowSerializer(many=True)
    total_assets = serializers.IntegerField(help_text=MONEY)
    liabilities = LedgerAmountRowSerializer(many=True)
    total_liabilities = serializers.IntegerField(help_text=MONEY)
    equity = LedgerAmountRowSerializer(many=True)
    current_earnings = serializers.IntegerField(
        help_text="All revenue minus all expense up to the date (no year-end close yet)"
    )
    total_equity = serializers.IntegerField(help_text="Equity accounts plus current earnings")
    total_liabilities_and_equity = serializers.IntegerField(help_text=MONEY)
    balanced = serializers.BooleanField()


class LedgerGeneralLedgerRowSerializer(serializers.Serializer):
    entry_id = serializers.UUIDField()
    entry_date = serializers.DateField()
    reference = serializers.CharField()
    source = serializers.ChoiceField(choices=EntrySource.choices)  # type: ignore[assignment]
    memo = serializers.CharField(allow_blank=True)
    line_memo = serializers.CharField(allow_blank=True)
    debit = serializers.IntegerField(help_text=MONEY)
    credit = serializers.IntegerField(help_text=MONEY)
    balance = serializers.IntegerField(help_text="Running balance on the account's normal side")


class LedgerGeneralLedgerSerializer(serializers.Serializer):
    account = LedgerAccountSerializer()
    start = serializers.DateField()
    end = serializers.DateField()
    currency = serializers.CharField()
    opening_balance = serializers.IntegerField(help_text=MONEY)
    closing_balance = serializers.IntegerField(help_text=MONEY)
    total_debit = serializers.IntegerField(help_text=MONEY)
    total_credit = serializers.IntegerField(help_text=MONEY)
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    rows = LedgerGeneralLedgerRowSerializer(many=True)


def entry_row(entry: Any, currency: str, *, is_reversed: bool) -> dict[str, Any]:
    return {
        "id": entry.id,
        "entry_date": entry.entry_date,
        "source": entry.source,
        "reference": entry.reference,
        "memo": entry.memo,
        "total": int(entry.total),
        "currency": currency,
        "line_count": getattr(entry, "line_count", None) or entry.lines.count(),
        "reverses_id": entry.reverses_id,
        "is_reversed": is_reversed,
        "created_at": entry.created_at,
        "created_by_id": entry.created_by_id,
    }
