from rest_framework import serializers

from apps.integrations.printing.escpos import WIDTHS

from ..models import JobKind, JobStatus, PrinterKind


class PrinterSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    kind = serializers.ChoiceField(choices=PrinterKind.choices, read_only=True)
    width = serializers.IntegerField(read_only=True)
    station_id = serializers.UUIDField(read_only=True, allow_null=True)
    opens_drawer = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    token_prefix = serializers.CharField(read_only=True)
    last_seen_at = serializers.DateTimeField(read_only=True, allow_null=True)
    queued = serializers.IntegerField(read_only=True)


class PrinterWithTokenSerializer(PrinterSerializer):
    """Returned once, on create and on token rotation: the only time the token is shown."""

    bridge_token = serializers.CharField(read_only=True)


class PrinterCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    kind = serializers.ChoiceField(choices=PrinterKind.choices)
    width = serializers.ChoiceField(choices=list(WIDTHS), default=42)
    station_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    opens_drawer = serializers.BooleanField(required=False, default=False)


class PrinterUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60, required=False)
    width = serializers.ChoiceField(choices=list(WIDTHS), required=False)
    station_id = serializers.UUIDField(required=False, allow_null=True)
    opens_drawer = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)


class PrintJobSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    printer_id = serializers.UUIDField(read_only=True)
    printer_name = serializers.CharField(source="printer.name", read_only=True)
    kind = serializers.ChoiceField(choices=JobKind.choices, read_only=True)
    status = serializers.ChoiceField(choices=JobStatus.choices, read_only=True)
    title = serializers.CharField(source="label", read_only=True)
    attempts = serializers.IntegerField(read_only=True)
    last_error = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    printed_at = serializers.DateTimeField(read_only=True, allow_null=True)


class PrintReceiptSerializer(serializers.Serializer):
    check_id = serializers.UUIDField()
    printer_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    open_drawer = serializers.BooleanField(required=False, allow_null=True, default=None)


class PrintChitSerializer(serializers.Serializer):
    ticket_id = serializers.UUIDField()
    printer_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class BridgeJobSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=JobKind.choices)
    escpos_b64 = serializers.CharField(help_text="Base64 ESC/POS bytes to send to the printer.")
    attempt = serializers.IntegerField()


class BridgeJobsSerializer(serializers.Serializer):
    jobs = BridgeJobSerializer(many=True)


class BridgeResultSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    error = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class BridgeAckSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=JobStatus.choices)
