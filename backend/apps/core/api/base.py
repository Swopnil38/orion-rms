"""Small helpers shared by location-scoped API views."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.core.access import AccessContext


class LocationAPIView(APIView):
    """An APIView under ``/locations/{location_id}/``; ``OrionPermission`` resolves access."""

    @property
    def access(self) -> AccessContext:
        return self.request.access  # type: ignore[attr-defined]

    @property
    def location(self) -> Any:
        return self.access.location

    @property
    def organization(self) -> Any:
        return self.access.organization

    @property
    def actor(self) -> Any:
        return self.request.user

    def validated(
        self,
        serializer_class: type[serializers.Serializer],
        request: Request | None = None,
        *,
        partial: bool = False,
    ) -> dict[str, Any]:
        serializer = serializer_class(data=(request or self.request).data, partial=partial)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def has_perm(self, permission: str) -> bool:
        return permission in self.access.permissions


MONEY_SCHEMA = {
    "type": "object",
    "properties": {"amount": {"type": "integer"}, "currency": {"type": "string"}},
    "required": ["amount", "currency"],
}


@extend_schema_field(MONEY_SCHEMA)
class MoneyField(serializers.Field):
    """``{"amount": int, "currency": str}`` on output; accepts an int of minor units on input."""

    def to_representation(self, value: int) -> dict[str, Any]:
        currency = self.context.get("currency", "USD")
        return {"amount": int(value), "currency": currency}

    def to_internal_value(self, data: Any) -> int:
        if isinstance(data, dict):
            data = data.get("amount")
        if isinstance(data, bool) or not isinstance(data, int):
            raise serializers.ValidationError(
                "Enter an amount in minor units (cents) as an integer."
            )
        return data
