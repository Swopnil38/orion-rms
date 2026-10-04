from rest_framework import serializers

from apps.tenancy.api.serializers import CurrentDeviceSerializer, LocationSerializer


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False, max_length=256)


class PinLoginSerializer(serializers.Serializer):
    pin = serializers.RegexField(r"^\d{4,6}$", max_length=6)


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(trim_whitespace=False, max_length=256)


class UserSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="public_id")
    email = serializers.EmailField()
    full_name = serializers.CharField()


class LocationAccessSerializer(serializers.Serializer):
    location = LocationSerializer()
    roles = serializers.ListField(child=serializers.CharField())
    permissions = serializers.ListField(child=serializers.CharField())


class MfaStateSerializer(serializers.Serializer):
    pending = serializers.ChoiceField(choices=["verify", "enroll"], allow_null=True)
    enrolled = serializers.BooleanField()
    is_required = serializers.BooleanField()
    recovery_codes_remaining = serializers.IntegerField()


class SessionSerializer(serializers.Serializer):
    user = UserSerializer()
    session_kind = serializers.ChoiceField(choices=["password", "pin"])
    device = CurrentDeviceSerializer(allow_null=True)
    mfa = MfaStateSerializer()
    locations = LocationAccessSerializer(many=True)


TOTP_CODE = r"^\s*\d{3}\s?\d{3}\s*$"


class MfaEnrollmentSerializer(serializers.Serializer):
    secret = serializers.CharField()
    otpauth_uri = serializers.CharField()


class MfaConfirmSerializer(serializers.Serializer):
    code = serializers.RegexField(TOTP_CODE, max_length=9)


class MfaCodeSerializer(serializers.Serializer):
    code = serializers.RegexField(TOTP_CODE, max_length=9, required=False)
    recovery_code = serializers.CharField(max_length=32, required=False)

    def validate(self, attrs: dict[str, str]) -> dict[str, str]:
        if bool(attrs.get("code")) == bool(attrs.get("recovery_code")):
            raise serializers.ValidationError("Enter either a code or a recovery code.")
        return attrs


class MfaConfirmedSerializer(serializers.Serializer):
    recovery_codes = serializers.ListField(child=serializers.CharField())
    session = SessionSerializer()


class CsrfSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


class ApprovalRequestSerializer(serializers.Serializer):
    pin = serializers.RegexField(r"^\d{4,6}$")
    action = serializers.CharField(max_length=64)


class ApprovalSerializer(serializers.Serializer):
    token = serializers.CharField()
    approver_name = serializers.CharField()
    action = serializers.CharField()
    expires_at = serializers.DateTimeField()
