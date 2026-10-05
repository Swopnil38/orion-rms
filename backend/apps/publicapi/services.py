"""API keys, rate limits and outbound webhooks (INT-10)."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.crypto import decrypt_bytes, encrypt_bytes, keyed_digest
from apps.integrations import registry
from apps.integrations.outbound_webhooks import WebhookTransportError

from .models import (
    ApiKey,
    DeliveryStatus,
    WebhookAttempt,
    WebhookDelivery,
    WebhookEndpoint,
)

SCOPES = ("menu:read", "checks:read", "sales:read", "inventory:read")
EVENT_TYPES = (
    "check.closed",
    "payment.succeeded",
    "payment.refunded",
    "menu.item_availability_changed",
    "inventory.stock_low",
)
KEY_PURPOSE = "api-key"
MAX_RATE_LIMIT = 6000
# Seconds to wait after the nth failed attempt; after the last one the delivery is given up on.
BACKOFF_SECONDS = (30, 120, 600, 3600, 6 * 3600, 24 * 3600)
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
DISABLE_AFTER_DEAD = 5
SIGNATURE_TOLERANCE_SECONDS = 300


# --- API keys ------------------------------------------------------------------------------------


class InvalidApiKey(errors.DomainError):
    status_code = 401
    code = "invalid_api_key"
    default_message = "Invalid API key."


class InsufficientScope(errors.DomainError):
    status_code = 403
    code = "insufficient_scope"
    default_message = "This API key does not have the scope this endpoint needs."


def create_api_key(
    *,
    organization: Any,
    name: str,
    scopes: list[str],
    rate_limit_per_minute: int = 60,
    expires_at: datetime | None = None,
    actor: Any,
) -> tuple[ApiKey, str]:
    """Create a key. The plaintext is returned once and never stored."""
    name = name.strip()
    if not name:
        raise errors.ValidationError(fields={"name": ["Give the key a name."]})
    unknown = sorted(set(scopes) - set(SCOPES))
    if not scopes or unknown:
        raise errors.ValidationError(
            fields={
                "scopes": [f"Unknown scope: {', '.join(unknown)}." if unknown else "Pick a scope."]
            }
        )
    if not 1 <= rate_limit_per_minute <= MAX_RATE_LIMIT:
        raise errors.ValidationError(
            fields={"rate_limit_per_minute": [f"Use 1 to {MAX_RATE_LIMIT} requests per minute."]}
        )
    if expires_at is not None and expires_at <= timezone.now():
        raise errors.ValidationError(fields={"expires_at": ["Pick a time in the future."]})
    prefix = secrets.token_hex(4)
    plaintext = f"ok_{prefix}_{secrets.token_urlsafe(32)}"
    with transaction.atomic():
        key = ApiKey.objects.create(
            organization=organization,
            created_by=actor,
            name=name,
            prefix=prefix,
            key_hash=keyed_digest(plaintext, purpose=KEY_PURPOSE),
            scopes=sorted(set(scopes)),
            rate_limit_per_minute=rate_limit_per_minute,
            expires_at=expires_at,
        )
        audit.record(
            organization_id=organization.id,
            action="api_key.created",
            object_type="api_key",
            object_id=str(key.id),
            actor_id=actor.id,
            after={"name": key.name, "scopes": key.scopes, "prefix": prefix},
        )
    return key, plaintext


def revoke_api_key(*, key: ApiKey, actor: Any) -> ApiKey:
    with transaction.atomic():
        locked = ApiKey.objects.select_for_update().get(pk=key.pk)
        if locked.revoked_at is None:
            locked.revoked_at = timezone.now()
            locked.revoked_by = actor
            locked.save(update_fields=["revoked_at", "revoked_by", "updated_at"])
            audit.record(
                organization_id=locked.organization_id,
                action="api_key.revoked",
                object_type="api_key",
                object_id=str(locked.id),
                actor_id=actor.id,
                before={"name": locked.name, "prefix": locked.prefix},
            )
    return locked


def authenticate_key(raw: str) -> ApiKey:
    """The live key for a presented plaintext, or an authentication error (one message for every
    failure so a probe learns nothing)."""
    invalid = InvalidApiKey()
    if not raw.startswith("ok_") or len(raw) > 128:
        raise invalid
    digest = keyed_digest(raw, purpose=KEY_PURPOSE)
    key = ApiKey.objects.filter(key_hash=digest).first()
    if key is None or not hmac.compare_digest(key.key_hash, digest):
        raise invalid
    if key.revoked_at is not None or (key.expires_at and key.expires_at <= timezone.now()):
        raise invalid
    return key


def touch_last_used(key: ApiKey) -> None:
    """Record use at most once a minute per key."""
    if cache.add(f"apikey-used:{key.id}", 1, timeout=60):
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())


def consume_rate_limit(key: ApiKey) -> tuple[int, int]:
    """Count one request in the key's current minute. Returns (remaining, seconds to reset) or
    raises ``RateLimited`` (the view adds ``Retry-After``)."""
    now = int(time.time())
    window = now // 60
    cache_key = f"apikey-rl:{key.id}:{window}"
    cache.add(cache_key, 0, timeout=70)
    try:
        count = int(cache.incr(cache_key))
    except ValueError:  # expired between add and incr
        cache.set(cache_key, 1, timeout=70)
        count = 1
    reset = (window + 1) * 60 - now
    if count > key.rate_limit_per_minute:
        exc = errors.RateLimited("This API key has reached its rate limit.")
        exc.retry_after = reset  # type: ignore[attr-defined]
        raise exc
    return key.rate_limit_per_minute - count, reset


# --- Webhook endpoints ---------------------------------------------------------------------------


def _validate_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    bad = errors.ValidationError(fields={"url": ["Enter a public https:// address."]})
    if parts.scheme != "https" or not host or parts.username or parts.password:
        raise bad
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        raise bad
    try:
        if not ipaddress.ip_address(host).is_global:
            raise bad
    except ValueError:
        pass  # a name; resolved and re-checked by the transport at delivery time
    return url.strip()


def _validate_events(event_types: list[str]) -> list[str]:
    unknown = sorted(set(event_types) - set(EVENT_TYPES))
    if not event_types or unknown:
        raise errors.ValidationError(
            fields={
                "event_types": [
                    f"Unknown event type: {', '.join(unknown)}." if unknown else "Pick an event."
                ]
            }
        )
    return sorted(set(event_types))


def _new_secret() -> str:
    return f"whsec_{secrets.token_urlsafe(32)}"


def endpoint_secret(endpoint: WebhookEndpoint) -> str:
    return decrypt_bytes(endpoint.secret_encrypted.encode()).decode()


def create_endpoint(
    *, organization: Any, url: str, event_types: list[str], description: str = "", actor: Any
) -> tuple[WebhookEndpoint, str]:
    """Create an endpoint. The signing secret is returned once here (and on rotation)."""
    secret = _new_secret()
    with transaction.atomic():
        endpoint = WebhookEndpoint.objects.create(
            organization=organization,
            created_by=actor,
            url=_validate_url(url),
            event_types=_validate_events(event_types),
            description=description.strip()[:120],
            secret_encrypted=encrypt_bytes(secret.encode()).decode(),
        )
        audit.record(
            organization_id=organization.id,
            action="webhook_endpoint.created",
            object_type="webhook_endpoint",
            object_id=str(endpoint.id),
            actor_id=actor.id,
            after={"url": endpoint.url, "event_types": endpoint.event_types},
        )
    return endpoint, secret


def update_endpoint(
    *, endpoint: WebhookEndpoint, data: dict[str, Any], actor: Any
) -> WebhookEndpoint:
    with transaction.atomic():
        locked = WebhookEndpoint.objects.select_for_update().get(pk=endpoint.pk)
        before = {"url": locked.url, "event_types": locked.event_types, "active": locked.is_active}
        if "url" in data:
            locked.url = _validate_url(data["url"])
        if "event_types" in data:
            locked.event_types = _validate_events(data["event_types"])
        if "description" in data:
            locked.description = str(data["description"]).strip()[:120]
        if "is_active" in data:
            locked.is_active = bool(data["is_active"])
            if locked.is_active:  # re-enabling clears the failure streak
                locked.disabled_reason = ""
                locked.consecutive_failures = 0
        locked.save()
        audit.record(
            organization_id=locked.organization_id,
            action="webhook_endpoint.updated",
            object_type="webhook_endpoint",
            object_id=str(locked.id),
            actor_id=actor.id,
            before=before,
            after={
                "url": locked.url,
                "event_types": locked.event_types,
                "active": locked.is_active,
            },
        )
    return locked


def rotate_endpoint_secret(*, endpoint: WebhookEndpoint, actor: Any) -> tuple[WebhookEndpoint, str]:
    secret = _new_secret()
    with transaction.atomic():
        locked = WebhookEndpoint.objects.select_for_update().get(pk=endpoint.pk)
        locked.secret_encrypted = encrypt_bytes(secret.encode()).decode()
        locked.save(update_fields=["secret_encrypted", "updated_at"])
        audit.record(
            organization_id=locked.organization_id,
            action="webhook_endpoint.secret_rotated",
            object_type="webhook_endpoint",
            object_id=str(locked.id),
            actor_id=actor.id,
        )
    return locked, secret


def delete_endpoint(*, endpoint: WebhookEndpoint, actor: Any) -> None:
    """Soft delete: the delivery log keeps its endpoint."""
    with transaction.atomic():
        endpoint.deleted_at = timezone.now()
        endpoint.is_active = False
        endpoint.save(update_fields=["deleted_at", "is_active", "updated_at"])
        audit.record(
            organization_id=endpoint.organization_id,
            action="webhook_endpoint.deleted",
            object_type="webhook_endpoint",
            object_id=str(endpoint.id),
            actor_id=actor.id,
            before={"url": endpoint.url},
        )


# --- Signing and delivery ------------------------------------------------------------------------


def sign(secret: str, timestamp: int, body: bytes) -> str:
    """``v1`` signature: HMAC-SHA256 over ``"{timestamp}.{body}"`` (verify and reject stale
    timestamps on the receiving side)."""
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return mac.hexdigest()


def verify_signature(
    *,
    secret: str,
    header: str,
    body: bytes,
    now: int | None = None,
    tolerance: int = SIGNATURE_TOLERANCE_SECONDS,
) -> bool:
    """Receiver-side check, shipped so integrators (and our tests) share one definition."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        timestamp = int(parts["t"])
        given = parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs((now if now is not None else int(time.time())) - timestamp) > tolerance:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), given)


def _envelope(delivery: WebhookDelivery) -> bytes:
    body = {
        "id": str(delivery.event_id),
        "type": delivery.event_type,
        "created": delivery.created_at.isoformat(),
        "organization_id": str(delivery.organization_id),
        "data": delivery.payload,
    }
    return json.dumps(body, separators=(",", ":"), sort_keys=True).encode()


def queue_event(
    *, organization_id: UUID, event_type: str, event_id: UUID, data: dict[str, Any]
) -> list[UUID]:
    """Create one pending delivery per active endpoint subscribed to ``event_type``. Idempotent on
    (endpoint, event id): replaying an event creates nothing new. Returns the new delivery ids."""
    created: list[UUID] = []
    endpoints = WebhookEndpoint.objects.filter(
        organization_id=organization_id, is_active=True, deleted_at__isnull=True
    )
    for endpoint in endpoints:
        if event_type not in endpoint.event_types:
            continue
        delivery, was_created = WebhookDelivery.objects.get_or_create(
            endpoint=endpoint,
            event_id=event_id,
            defaults={
                "organization_id": organization_id,
                "event_type": event_type,
                "payload": data,
                "next_attempt_at": timezone.now(),
            },
        )
        if was_created:
            created.append(delivery.id)
    return created


def attempt_delivery(delivery_id: UUID | str, *, force: bool = False) -> WebhookDelivery:
    """Make one HTTP attempt. Safe to call twice: a delivered or given-up delivery is left alone,
    and one that is not yet due waits for its retry time (unless ``force``)."""
    with transaction.atomic():
        delivery = (
            WebhookDelivery.objects.select_for_update(of=("self",))
            .select_related("endpoint")
            .get(pk=delivery_id)
        )
        if delivery.status == DeliveryStatus.DELIVERED or (
            delivery.status == DeliveryStatus.DEAD and not force
        ):
            return delivery
        now = timezone.now()
        if not force and delivery.next_attempt_at and delivery.next_attempt_at > now:
            return delivery
        endpoint = delivery.endpoint
        if endpoint.deleted_at is not None or not endpoint.is_active:
            delivery.status = DeliveryStatus.DEAD
            delivery.last_error = "Endpoint disabled."
            delivery.next_attempt_at = None
            delivery.save()
            return delivery
        body = _envelope(delivery)
        timestamp = int(now.timestamp())
        signature = sign(endpoint_secret(endpoint), timestamp, body)
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ORION-Webhooks/1",
            "Orion-Event-Id": str(delivery.event_id),
            "Orion-Event-Type": delivery.event_type,
            "Orion-Delivery-Id": str(delivery.id),
            "Orion-Signature": f"t={timestamp},v1={signature}",
        }
        started = time.monotonic()
        status_code: int | None = None
        error = ""
        try:
            response = registry.webhook_transport().post(
                url=endpoint.url, headers=headers, body=body
            )
            status_code = response.status_code
            if not 200 <= status_code < 300:
                error = f"HTTP {status_code}"
        except WebhookTransportError as exc:
            error = str(exc)[:150] or "Unreachable"
        duration = int((time.monotonic() - started) * 1000)
        delivery.attempts += 1
        delivery.last_status_code = status_code
        delivery.last_error = error
        WebhookAttempt.objects.create(
            organization_id=delivery.organization_id,
            delivery=delivery,
            number=delivery.attempts,
            status_code=status_code,
            error=error,
            duration_ms=duration,
        )
        if not error:
            delivery.status = DeliveryStatus.DELIVERED
            delivery.delivered_at = timezone.now()
            delivery.next_attempt_at = None
            if endpoint.consecutive_failures:
                endpoint.consecutive_failures = 0
                endpoint.save(update_fields=["consecutive_failures", "updated_at"])
        elif delivery.attempts >= MAX_ATTEMPTS:
            delivery.status = DeliveryStatus.DEAD
            delivery.next_attempt_at = None
            endpoint.consecutive_failures += 1
            if endpoint.consecutive_failures >= DISABLE_AFTER_DEAD:
                endpoint.is_active = False
                endpoint.disabled_reason = "Disabled after repeated failed deliveries."
            endpoint.save(
                update_fields=["consecutive_failures", "is_active", "disabled_reason", "updated_at"]
            )
        else:
            delivery.status = DeliveryStatus.FAILED
            delivery.next_attempt_at = now + timedelta(
                seconds=BACKOFF_SECONDS[delivery.attempts - 1]
            )
        delivery.save()
    return delivery


def due_delivery_ids(*, limit: int = 200) -> list[UUID]:
    return list(
        WebhookDelivery.objects.filter(
            status__in=(DeliveryStatus.PENDING, DeliveryStatus.FAILED),
            next_attempt_at__lte=timezone.now(),
        )
        .order_by("next_attempt_at")
        .values_list("id", flat=True)[:limit]
    )


def redeliver(*, delivery: WebhookDelivery, actor: Any) -> WebhookDelivery:
    """Manually send a delivery again (also revives a given-up one)."""
    with transaction.atomic():
        locked = WebhookDelivery.objects.select_for_update().get(pk=delivery.pk)
        if locked.status == DeliveryStatus.DEAD:
            locked.status = DeliveryStatus.FAILED
            locked.save(update_fields=["status", "updated_at"])
        audit.record(
            organization_id=locked.organization_id,
            action="webhook_delivery.redelivered",
            object_type="webhook_delivery",
            object_id=str(locked.id),
            actor_id=actor.id,
        )
    return attempt_delivery(locked.id, force=True)


def send_test_event(*, endpoint: WebhookEndpoint, actor: Any) -> WebhookDelivery:
    from apps.core.ids import uuid7

    delivery = WebhookDelivery.objects.create(
        organization_id=endpoint.organization_id,
        endpoint=endpoint,
        event_id=uuid7(),
        event_type="ping",
        payload={"message": "Test event from ORION."},
        next_attempt_at=timezone.now(),
    )
    return attempt_delivery(delivery.id, force=True)
