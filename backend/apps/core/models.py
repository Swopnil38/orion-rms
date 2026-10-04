"""Base models shared by every domain app (Architecture §5.1).

Default managers are deliberately *not* auto-filtered by tenant. Every selector and view
scopes explicitly with ``for_org`` / ``for_location``.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models

from .ids import uuid7


class TenantScopedQuerySet(models.QuerySet):
    def for_org(self, org: Any) -> TenantScopedQuerySet:
        return self.filter(organization=org)

    def for_location(self, location: Any) -> TenantScopedQuerySet:
        return self.filter(organization_id=location.organization_id, location=location)


class BaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantModel(BaseModel):
    """A record owned by exactly one Organization."""

    organization = models.ForeignKey(
        "tenancy.Organization", on_delete=models.PROTECT, related_name="+", db_index=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        abstract = True


class LocationModel(TenantModel):
    """A record owned by one Location (and therefore its Organization)."""

    location = models.ForeignKey(
        "tenancy.Location", on_delete=models.PROTECT, related_name="+", db_index=True
    )

    class Meta:
        abstract = True


class AppendOnlyModel(models.Model):
    """Rows can be inserted but never updated or deleted (audit, ledgers, payment history)."""

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError(f"{type(self).__name__} is append-only; rows cannot be updated.")
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        raise PermissionError(f"{type(self).__name__} is append-only; rows cannot be deleted.")


class IdempotencyRecord(models.Model):
    """A processed write request, replayed when the same Idempotency-Key arrives again."""

    id = models.BigAutoField(primary_key=True)
    scope = models.CharField(max_length=128)
    key = models.CharField(max_length=128)
    method = models.CharField(max_length=8)
    path = models.CharField(max_length=512)
    request_hash = models.CharField(max_length=64)
    status_code = models.PositiveSmallIntegerField(null=True)
    response_body = models.BinaryField(null=True)
    content_type = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "core_idempotency"
        constraints = [
            models.UniqueConstraint(fields=["scope", "key"], name="core_idempotency_scope_key")
        ]

    def __str__(self) -> str:
        return f"{self.method} {self.path} [{self.key}]"
