from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.integrations.accounting import PROVIDERS

from ..models import SyncStatus


class ConnectionSerializer(serializers.Serializer):
    connected = serializers.BooleanField()
    provider = serializers.CharField(allow_blank=True)
    tenant_id = serializers.CharField(allow_blank=True)
    needs_reauth = serializers.BooleanField()
    connected_at = serializers.DateTimeField(allow_null=True)


class ConnectWriteSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=PROVIDERS)
    code = serializers.CharField(max_length=2000, trim_whitespace=True)
    state = serializers.CharField(max_length=200)
    tenant_id = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class AuthorizeUrlSerializer(serializers.Serializer):
    url = serializers.CharField()
    state = serializers.CharField()


class ExternalAccountSerializer(serializers.Serializer):
    id = serializers.CharField()
    code = serializers.CharField()
    name = serializers.CharField()
    type = serializers.CharField()


class MappingRowSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    account_id = serializers.CharField(allow_blank=True)
    account_name = serializers.CharField(allow_blank=True)


class MappingEntrySerializer(serializers.Serializer):
    key = serializers.CharField(max_length=140)
    account_id = serializers.CharField(max_length=120, allow_blank=True)


class MappingWriteSerializer(serializers.Serializer):
    entries = serializers.ListField(child=MappingEntrySerializer(), min_length=1, max_length=200)


class JournalLineSerializer(serializers.Serializer):
    key = serializers.CharField()
    description = serializers.CharField()
    debit = serializers.IntegerField(help_text="Minor units")
    credit = serializers.IntegerField(help_text="Minor units")
    account_name = serializers.CharField(allow_blank=True, required=False)


class JournalPreviewSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    currency = serializers.CharField()
    lines = JournalLineSerializer(many=True)
    debit_total = serializers.IntegerField()
    credit_total = serializers.IntegerField()
    unmapped_keys = serializers.ListField(child=serializers.CharField())
    summary = serializers.DictField()


class SyncWriteSerializer(serializers.Serializer):
    business_day = serializers.DateField()


class SyncSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    business_day = serializers.DateField()
    provider = serializers.CharField()
    status = serializers.ChoiceField(choices=SyncStatus.choices)
    reference = serializers.CharField()
    external_id = serializers.CharField()
    debit_total = serializers.IntegerField()
    credit_total = serializers.IntegerField()
    attempts = serializers.IntegerField()
    last_error = serializers.CharField()
    next_attempt_at = serializers.DateTimeField(allow_null=True)
    synced_at = serializers.DateTimeField(allow_null=True)


class LogEntrySerializer(serializers.Serializer):
    event = serializers.CharField()
    ok = serializers.BooleanField()
    message = serializers.CharField()
    attempt = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class SyncDetailSerializer(SyncSerializer):
    lines = JournalLineSerializer(many=True)
    summary = serializers.DictField()
    log = LogEntrySerializer(many=True)


class ReconRowSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    status = serializers.CharField()
    matched = serializers.BooleanField()
    external_id = serializers.CharField()
    orion = serializers.DictField()
    synced = serializers.DictField(allow_null=True)
    variance = serializers.DictField(child=serializers.IntegerField())


def sync_row(s: Any) -> dict[str, Any]:
    return {
        "id": s.id,
        "business_day": s.business_day,
        "provider": s.provider,
        "status": s.status,
        "reference": s.reference,
        "external_id": s.external_id,
        "debit_total": int(s.debit_total),
        "credit_total": int(s.credit_total),
        "attempts": s.attempts,
        "last_error": s.last_error,
        "next_attempt_at": s.next_attempt_at,
        "synced_at": s.synced_at,
    }
