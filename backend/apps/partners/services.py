"""Channel partner business logic (INT-07 delivery aggregators).

Money rules: the provider's total is stored for reconciliation only. The check is priced by the
orders service from our own menu, never from provider numbers.

An inbound delivery order is never silently dropped and never half-injected: if any item or
modifier is unmapped the whole order waits (``needs_mapping``) and managers are notified; once
mapped it moves on. If injection fails (an 86'd item, say) it becomes ``failed`` with the reason.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import permissions as perms
from apps.accounts import selectors as accounts_selectors
from apps.audit import services as audit
from apps.core import crypto, errors
from apps.integrations import registry
from apps.integrations.delivery import (
    Credentials,
    MenuPushItem,
    ProviderLine,
    ProviderModifier,
    ProviderOrder,
    StatusUpdate,
)
from apps.menu import selectors as menu
from apps.notifications import services as notifications
from apps.orders import services as order_services

from . import selectors
from .models import (
    DELIVERY_PROVIDERS,
    OPEN_DELIVERY,
    DeliveryOrder,
    DeliveryStatus,
    ExternalMapping,
    JobKind,
    JobStatus,
    OutboundJob,
    PartnerConnection,
    Provider,
    SignedNonce,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 6
MAX_BACKOFF = timedelta(hours=1)
CONNECTION_FIELDS = {"enabled", "auto_accept", "options", "store_id"}
# Statuses a manager may push to the provider after the order was accepted.
PROGRESS_STATUSES = {
    DeliveryStatus.READY: {DeliveryStatus.ACCEPTED},
    DeliveryStatus.PICKED_UP: {DeliveryStatus.ACCEPTED, DeliveryStatus.READY},
}


# --- Connections and credentials -----------------------------------------------------------------


def _seal(credentials: dict[str, Any]) -> bytes:
    return crypto.encrypt_bytes(json.dumps(credentials).encode())


def credentials_for(connection: PartnerConnection) -> Credentials:
    raw = bytes(connection.credentials_enc or b"")
    if not raw:
        return Credentials()
    return Credentials.from_dict(json.loads(crypto.decrypt_bytes(raw)))


def has_credentials(connection: PartnerConnection) -> bool:
    return bool(credentials_for(connection).webhook_secret)


def _check_credentials(credentials: dict[str, Any]) -> dict[str, str]:
    allowed = {"webhook_secret", "client_id", "client_secret"}
    unknown = set(credentials) - allowed
    if unknown:
        raise errors.ValidationError(fields={"credentials": [f"Unknown field: {sorted(unknown)}"]})
    return {k: str(v) for k, v in credentials.items()}


@transaction.atomic
def create_connection(
    *,
    location: Any,
    provider: str,
    store_id: str,
    credentials: dict[str, Any] | None = None,
    enabled: bool = False,
    auto_accept: bool = False,
    options: dict[str, Any] | None = None,
    actor: Any = None,
) -> PartnerConnection:
    if provider not in Provider.values:
        raise errors.ValidationError(fields={"provider": ["Unknown provider."]})
    store_id = store_id.strip()
    if not store_id:
        raise errors.ValidationError(fields={"store_id": ["Enter the provider's store id."]})
    if PartnerConnection.objects.filter(location=location, provider=provider).exists():
        raise errors.Conflict("This provider is already connected here.", code="already_connected")
    try:
        with transaction.atomic():
            connection = PartnerConnection.objects.create(
                organization_id=location.organization_id,
                location=location,
                provider=provider,
                store_id=store_id,
                enabled=enabled,
                auto_accept=auto_accept if provider in DELIVERY_PROVIDERS else False,
                options=options or {},
                credentials_enc=_seal(_check_credentials(credentials or {})),
                created_by=actor if getattr(actor, "pk", None) else None,
            )
    except IntegrityError:
        raise errors.Conflict(
            "That store id is already connected to another location.", code="store_id_taken"
        ) from None
    _audit(connection, actor, "partners.connection_created", after={"enabled": enabled})
    return connection


@transaction.atomic
def update_connection(
    *,
    connection: PartnerConnection,
    data: dict[str, Any],
    credentials: dict[str, Any] | None = None,
    actor: Any = None,
) -> PartnerConnection:
    connection = PartnerConnection.objects.select_for_update().get(pk=connection.pk)
    before = {k: getattr(connection, k) for k in ("enabled", "auto_accept", "store_id")}
    for key in CONNECTION_FIELDS & set(data):
        setattr(connection, key, data[key])
    if connection.provider not in DELIVERY_PROVIDERS:
        connection.auto_accept = False
    if credentials is not None:
        merged = credentials_for(connection).as_dict()
        merged.update(_check_credentials(credentials))
        connection.credentials_enc = _seal(merged)
    if connection.enabled and not has_credentials(connection):
        raise errors.ValidationError(
            fields={"enabled": ["Add the webhook secret before enabling this connection."]}
        )
    try:
        with transaction.atomic():
            connection.save()
    except IntegrityError:
        raise errors.Conflict(
            "That store id is already connected to another location.", code="store_id_taken"
        ) from None
    _audit(
        connection,
        actor,
        "partners.connection_updated",
        before=before,
        after={k: getattr(connection, k) for k in before}
        | {"credentials_changed": credentials is not None},
    )
    return connection


def _audit(
    connection: PartnerConnection,
    actor: Any,
    action: str,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    audit.record(
        organization_id=connection.organization_id,
        location_id=connection.location_id,
        actor_id=getattr(actor, "pk", None),
        action=action,
        object_type="partner_connection",
        object_id=str(connection.id),
        before=before,
        after=after,
    )


# --- Notifications -------------------------------------------------------------------------------


def _notify_managers(
    location: Any, *, kind: str, title: str, body: str = "", link: str = ""
) -> None:
    user_ids = accounts_selectors.users_with_permission(location, perms.PARTNERS_OPERATE)
    notifications.notify_many(
        user_ids=user_ids,
        organization_id=location.organization_id,
        location_id=location.id,
        kind=kind,
        title=title,
        body=body,
        link=link,
    )


def _provider_name(provider: str) -> str:
    return str(Provider(provider).label)


def _label(order: DeliveryOrder) -> str:
    return f"{_provider_name(order.connection.provider)} order #{order.display_id}"


# --- Mappings (INT-07: never silently drop an unmapped item) -------------------------------------


def _ensure_mapping(
    connection: PartnerConnection, kind: str, external_id: str, name: str
) -> ExternalMapping:
    mapping, _ = ExternalMapping.objects.get_or_create(
        organization_id=connection.organization_id,
        connection=connection,
        kind=kind,
        external_id=external_id,
        defaults={"external_name": name[:200]},
    )
    return mapping


@transaction.atomic
def set_mapping(
    *,
    location: Any,
    mapping: ExternalMapping,
    item_id: UUID | None,
    option_id: UUID | None,
    actor: Any,
) -> ExternalMapping:
    """Map a provider item/modifier to a menu item/option (or clear it), then let any orders
    that were waiting on it move on."""
    mapping = ExternalMapping.objects.select_for_update().get(pk=mapping.pk)
    org = location.organization
    if mapping.kind == "item":
        if option_id is not None:
            raise errors.ValidationError(fields={"option_id": ["This is an item mapping."]})
        mapping.item = menu.get_item(org, item_id) if item_id else None
    else:
        if item_id is not None:
            raise errors.ValidationError(fields={"item_id": ["This is a modifier mapping."]})
        mapping.option = menu.get_modifier_option(org, option_id) if option_id else None
    mapping.save()
    audit.record(
        organization_id=location.organization_id,
        location_id=location.id,
        actor_id=getattr(actor, "pk", None),
        action="partners.mapping_set",
        object_type="external_mapping",
        object_id=str(mapping.id),
        after={"external_id": mapping.external_id, "item": str(item_id), "option": str(option_id)},
    )
    reevaluate_waiting(connection=mapping.connection)
    return mapping


def _unmapped(connection: PartnerConnection, order: ProviderOrder) -> list[str]:
    items = selectors.mapping_lookup(connection, "item")
    options = selectors.mapping_lookup(connection, "option")
    missing: list[str] = []
    for line in order.lines:
        row = items.get(line.external_id)
        if row is None or row.item_id is None:
            missing.append(line.name or line.external_id)
        for mod in line.modifiers:
            mrow = options.get(mod.external_id)
            if mrow is None or mrow.option_id is None:
                missing.append(mod.name or mod.external_id)
    return list(dict.fromkeys(missing))


def reevaluate_waiting(*, connection: PartnerConnection) -> int:
    """Move orders waiting for a mapping on once their items are mapped. Returns how many."""
    moved = 0
    for order in DeliveryOrder.objects.filter(
        connection=connection, status=DeliveryStatus.NEEDS_MAPPING
    ):
        if _advance(order.id) != DeliveryStatus.NEEDS_MAPPING:
            moved += 1
    return moved


# --- Inbound delivery orders ---------------------------------------------------------------------


def _parsed(order: DeliveryOrder) -> ProviderOrder:
    """Rebuild the normalised order stored on the row."""
    raw = order.payload
    return ProviderOrder(
        external_id=raw["external_id"],
        display_id=raw["display_id"],
        customer_name=raw["customer_name"],
        total=int(raw["total"]),
        currency=raw["currency"],
        notes=raw.get("notes", ""),
        scheduled_for=raw.get("scheduled_for", ""),
        lines=tuple(
            ProviderLine(
                external_id=line["external_id"],
                name=line["name"],
                quantity=int(line["quantity"]),
                notes=line.get("notes", ""),
                modifiers=tuple(ProviderModifier(**m) for m in line.get("modifiers", [])),
            )
            for line in raw["lines"]
        ),
    )


@transaction.atomic
def ingest_order(*, connection: PartnerConnection, parsed: ProviderOrder) -> DeliveryOrder:
    """Store an inbound order once per provider order id and move it forward."""
    order, created = DeliveryOrder.objects.get_or_create(
        connection=connection,
        external_id=parsed.external_id,
        defaults={
            "organization_id": connection.organization_id,
            "location": connection.location,
            "display_id": parsed.display_id[:40],
            "customer_name": parsed.customer_name[:120],
            "provider_total": parsed.total,
            "currency": parsed.currency,
            "payload": asdict(parsed),
        },
    )
    if not created:
        return order  # replayed order id under a new event id: nothing to do
    if parsed.currency != connection.location.currency:
        order.status = DeliveryStatus.FAILED
        order.problem = "The order currency does not match this location."
        order.save(update_fields=["status", "problem", "updated_at"])
        _notify_managers(
            connection.location,
            kind="partners.order_failed",
            title=f"{_provider_name(connection.provider)} order #{order.display_id} was refused",
            body=order.problem,
        )
        return order
    for line in parsed.lines:
        _ensure_mapping(connection, "item", line.external_id, line.name)
        for mod in line.modifiers:
            _ensure_mapping(connection, "option", mod.external_id, mod.name)
    _advance(order.id)
    order.refresh_from_db()
    return order


def _advance(order_id: UUID) -> str:
    """Decide what a waiting order needs next. Returns its new status."""
    with transaction.atomic():
        order = (
            DeliveryOrder.objects.select_for_update(of=("self",))
            .select_related("connection", "location")
            .get(pk=order_id)
        )
        if order.status not in (DeliveryStatus.NEEDS_MAPPING, DeliveryStatus.PENDING_ACCEPT):
            return str(order.status)
        parsed = _parsed(order)
        missing = _unmapped(order.connection, parsed)
        if missing:
            was = order.status
            order.status = DeliveryStatus.NEEDS_MAPPING
            order.problem = ("Map these items on the menu mapping screen: " + ", ".join(missing))[
                :300
            ]
            order.save(update_fields=["status", "problem", "updated_at"])
            if was != DeliveryStatus.NEEDS_MAPPING:
                _notify_managers(
                    order.location,
                    kind="partners.needs_mapping",
                    title=f"{_label(order)} needs mapping",
                    body=order.problem,
                )
            return str(order.status)
        order.status = DeliveryStatus.PENDING_ACCEPT
        order.problem = ""
        order.save(update_fields=["status", "problem", "updated_at"])
        if order.connection.auto_accept and order.connection.enabled:
            accept_order(order=order, actor=None)
            return DeliveryStatus.ACCEPTED
        _notify_managers(
            order.location,
            kind="partners.order_waiting",
            title=f"{_label(order)} is waiting",
            body=f"{order.customer_name}".strip(),
        )
        return str(order.status)


def _service_actor(location: Any) -> Any:
    """The user recorded as server on injected checks when nobody accepted them by hand."""
    managers = sorted(
        accounts_selectors.users_with_permission(location, perms.ORDERS_MANAGE_SETTINGS)
    )
    if not managers:
        raise errors.BusinessRuleViolation(
            "Add a general manager before accepting delivery orders.", code="no_manager"
        )
    return accounts_selectors.get_staff_member(location, managers[0])


def _check_notes(order: DeliveryOrder, parsed: ProviderOrder) -> str:
    return " · ".join(
        x
        for x in [
            f"{_provider_name(order.connection.provider)} #{order.display_id}",
            order.customer_name,
            parsed.notes,
            f"Scheduled for {parsed.scheduled_for}" if parsed.scheduled_for else "",
        ]
        if x
    )


def _lines_for(connection: PartnerConnection, parsed: ProviderOrder) -> list[dict[str, Any]]:
    items = selectors.mapping_lookup(connection, "item")
    options = selectors.mapping_lookup(connection, "option")
    lines: list[dict[str, Any]] = []
    for index, line in enumerate(parsed.lines):
        notes = line.notes
        mods = []
        for mod in line.modifiers:
            mods.append({"option_id": str(options[mod.external_id].option_id)})
            if mod.quantity > 1:
                notes = " · ".join(x for x in [notes, f"{mod.name} x{mod.quantity}"] if x)
        lines.append(
            {
                # deterministic ids make a replayed injection add nothing twice
                "id": uuid.uuid5(
                    uuid.NAMESPACE_URL, f"{connection.id}/{parsed.external_id}/{index}"
                ),
                "item_id": items[line.external_id].item_id,
                "quantity": line.quantity,
                "modifiers": mods,
                "notes": notes,
            }
        )
    return lines


@transaction.atomic
def accept_order(*, order: DeliveryOrder, actor: Any) -> DeliveryOrder:
    """Inject the order as a ``delivery`` check, send it to the kitchen and accept it at the
    provider. If injection fails the order becomes ``failed`` with the reason (nothing is lost)."""
    order = (
        DeliveryOrder.objects.select_for_update(of=("self",))
        .select_related("connection", "location")
        .get(pk=order.pk)
    )
    if order.status == DeliveryStatus.ACCEPTED:
        return order  # replay
    if order.status not in (DeliveryStatus.PENDING_ACCEPT, DeliveryStatus.FAILED):
        raise errors.InvalidTransition("This order cannot be accepted in its current state.")
    parsed = _parsed(order)
    if parsed.currency != order.location.currency:
        raise errors.BusinessRuleViolation(
            "The order currency does not match this location.", code="currency_mismatch"
        )
    if _unmapped(order.connection, parsed):
        order.status = DeliveryStatus.NEEDS_MAPPING
        order.save(update_fields=["status", "updated_at"])
        raise errors.BusinessRuleViolation(
            "Map every item before accepting this order.", code="needs_mapping"
        )
    server = actor if getattr(actor, "pk", None) else _service_actor(order.location)
    try:
        with transaction.atomic():
            check = order_services.open_check(
                location=order.location,
                actor=server,
                mode="counter",
                table_label=f"{_provider_name(order.connection.provider)} #{order.display_id}",
                covers=1,
                notes=_check_notes(order, parsed),
                client_id=uuid.uuid5(
                    uuid.NAMESPACE_URL, f"{order.connection_id}/{order.external_id}"
                ),
                source="delivery",
                external_ref=order.external_id,
            )
            check = order_services.add_items(
                check=check, items=_lines_for(order.connection, parsed), actor=server
            )
            order_services.send_items(check=check, actor=server)
    except errors.DomainError as exc:
        order.status = DeliveryStatus.FAILED
        order.problem = exc.message[:300]
        order.save(update_fields=["status", "problem", "updated_at"])
        _notify_managers(
            order.location,
            kind="partners.order_failed",
            title=f"{_label(order)} could not be entered",
            body=order.problem,
        )
        return order
    order.check_ref_id = check.id
    order.status = DeliveryStatus.ACCEPTED
    order.problem = ""
    order.accepted_at = timezone.now()
    order.save()
    enqueue_status(order, "accepted")
    return order


@transaction.atomic
def reject_order(*, order: DeliveryOrder, actor: Any, reason: str = "") -> DeliveryOrder:
    order = (
        DeliveryOrder.objects.select_for_update(of=("self",))
        .select_related("connection", "location")
        .get(pk=order.pk)
    )
    if order.status == DeliveryStatus.REJECTED:
        return order
    if order.status not in OPEN_DELIVERY:
        raise errors.InvalidTransition("Only an order that is not yet accepted can be rejected.")
    order.status = DeliveryStatus.REJECTED
    order.problem = reason[:300]
    order.save(update_fields=["status", "problem", "updated_at"])
    enqueue_status(order, "denied", reason=reason or "Restaurant could not take this order")
    _audit_order(order, actor, "partners.order_rejected", reason)
    return order


@transaction.atomic
def set_order_status(*, order: DeliveryOrder, status: str, actor: Any) -> DeliveryOrder:
    """Tell the provider the food is ready or picked up (status updates back to the provider)."""
    order = (
        DeliveryOrder.objects.select_for_update(of=("self",))
        .select_related("connection", "location")
        .get(pk=order.pk)
    )
    if status not in PROGRESS_STATUSES:
        raise errors.ValidationError(fields={"status": ["Use ready or picked_up."]})
    if order.status == status:
        return order
    if order.status not in PROGRESS_STATUSES[DeliveryStatus(status)]:
        raise errors.InvalidTransition(f"This order cannot be marked {status} now.")
    order.status = status
    order.save(update_fields=["status", "updated_at"])
    enqueue_status(order, status)
    return order


def _audit_order(order: DeliveryOrder, actor: Any, action: str, reason: str = "") -> None:
    audit.record(
        organization_id=order.organization_id,
        location_id=order.location_id,
        actor_id=getattr(actor, "pk", None),
        action=action,
        object_type="delivery_order",
        object_id=str(order.id),
        reason=reason,
    )


@transaction.atomic
def provider_canceled(
    *, connection: PartnerConnection, external_order_id: str
) -> DeliveryOrder | None:
    """The provider canceled an order. A check already sent to the kitchen is left for a manager
    to void with approval (never voided automatically)."""
    order = (
        DeliveryOrder.objects.select_for_update(of=("self",))
        .select_related("location", "connection")
        .filter(connection=connection, external_id=external_order_id)
        .first()
    )
    if order is None or order.status in (DeliveryStatus.CANCELED, DeliveryStatus.REJECTED):
        return order
    injected = order.check_ref_id is not None
    order.status = DeliveryStatus.CANCELED
    order.problem = (
        f"Canceled by {_provider_name(connection.provider)}. Void check if it is still open."
        if injected
        else f"Canceled by {_provider_name(connection.provider)}."
    )
    order.save(update_fields=["status", "problem", "updated_at"])
    _notify_managers(
        order.location,
        kind="partners.order_canceled",
        title=f"{_provider_name(connection.provider)} order #{order.display_id} was canceled",
        body=order.problem,
    )
    return order


def on_check_closed(*, check_id: UUID) -> None:
    order = selectors.delivery_order_for_check(check_id)
    if order is not None and order.status in (
        DeliveryStatus.ACCEPTED,
        DeliveryStatus.READY,
        DeliveryStatus.PICKED_UP,
    ):
        DeliveryOrder.objects.filter(pk=order.pk).update(
            status=DeliveryStatus.COMPLETED, updated_at=timezone.now()
        )


# --- Outbound jobs: status, menu and 86 sync, with a failure queue -------------------------------


def enqueue_job(
    connection: PartnerConnection, kind: str, payload: dict[str, Any] | None = None
) -> OutboundJob:
    job = OutboundJob.objects.create(
        organization_id=connection.organization_id,
        location_id=connection.location_id,
        connection=connection,
        kind=kind,
        payload=payload or {},
        next_attempt_at=timezone.now(),
    )
    job_id = str(job.id)

    def _kick() -> None:
        from .tasks import run_job

        run_job.delay(job_id)

    transaction.on_commit(_kick)
    return job


def enqueue_status(order: DeliveryOrder, status: str, *, reason: str = "") -> OutboundJob:
    return enqueue_job(
        order.connection,
        JobKind.STATUS,
        {"external_order_id": order.external_id, "status": status, "reason": reason},
    )


def _dispatch(job: OutboundJob) -> None:
    connection = job.connection
    creds = credentials_for(connection)
    if job.kind == JobKind.FEED:
        from . import google

        google.upload_feed(connection)
        return
    adapter = registry.delivery(connection.provider)
    if job.kind == JobKind.STATUS:
        adapter.send_status(
            store_id=connection.store_id,
            credentials=creds,
            update=StatusUpdate(
                external_order_id=job.payload["external_order_id"],
                status=job.payload["status"],
                reason=job.payload.get("reason", ""),
            ),
        )
    elif job.kind == JobKind.MENU:
        adapter.push_menu(
            store_id=connection.store_id, credentials=creds, items=_menu_items(connection)
        )
        PartnerConnection.objects.filter(pk=connection.pk).update(last_menu_sync_at=timezone.now())
    elif job.kind == JobKind.AVAILABILITY:
        adapter.set_item_availability(
            store_id=connection.store_id,
            credentials=creds,
            external_item_id=job.payload["external_item_id"],
            available=bool(job.payload["available"]),
        )
    else:  # pragma: no cover - guarded by JobKind choices
        raise ValueError(job.kind)


def run_job(job_id: UUID | str, *, now: datetime | None = None) -> OutboundJob | None:
    """Attempt one job. Success marks it done; failure schedules a retry with exponential
    backoff and, after ``MAX_ATTEMPTS``, parks it as dead and tells the managers."""
    now = now or timezone.now()
    with transaction.atomic():
        job = (
            OutboundJob.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("connection", "location")
            .filter(pk=job_id, status=JobStatus.PENDING, next_attempt_at__lte=now)
            .first()
        )
        if job is None:
            return None
        try:
            _dispatch(job)
        except Exception as exc:  # any provider failure is retried, never lost
            logger.warning("partner job failed", extra={"job_id": str(job.id), "kind": job.kind})
            job.attempts += 1
            job.last_error = f"{type(exc).__name__}: {exc}"[:300]
            if job.attempts >= MAX_ATTEMPTS:
                job.status = JobStatus.DEAD
                _notify_managers(
                    job.location,
                    kind="partners.job_dead",
                    title=f"{_provider_name(job.connection.provider)}: {job.kind} failed",
                    body=job.last_error,
                )
            else:
                job.next_attempt_at = now + min(
                    MAX_BACKOFF, timedelta(seconds=30 * 2 ** (job.attempts - 1))
                )
        else:
            job.status = JobStatus.DONE
            job.done_at = now
            job.last_error = ""
        job.save()
        return job


def process_due_jobs(*, now: datetime | None = None) -> int:
    now = now or timezone.now()
    done = 0
    for job_id in selectors.due_job_ids(now):
        job = run_job(job_id, now=now)
        if job is not None and job.status == JobStatus.DONE:
            done += 1
    return done


@transaction.atomic
def retry_job(*, job: OutboundJob, actor: Any) -> OutboundJob:
    """A manager re-queues a dead job from the failure queue."""
    job = OutboundJob.objects.select_for_update().get(pk=job.pk)
    if job.status != JobStatus.DEAD:
        raise errors.InvalidTransition("Only a failed job can be retried.")
    job.status = JobStatus.PENDING
    job.attempts = 0
    job.next_attempt_at = timezone.now()
    job.save()
    job_id = str(job.id)

    def _kick() -> None:
        from .tasks import run_job as run_job_task

        run_job_task.delay(job_id)

    transaction.on_commit(_kick)
    return job


def _menu_items(connection: PartnerConnection) -> list[MenuPushItem]:
    catalog = menu.catalog_for_location(connection.location, at=timezone.now())
    categories = {c.id: c.name for c in catalog.categories}
    return [
        MenuPushItem(
            external_id=str(i.id),
            name=i.name,
            description=i.description,
            price=i.price,
            category=categories.get(i.category_id, ""),
            available=not i.is_86d,
        )
        for i in catalog.items
    ]


@transaction.atomic
def sync_menu(*, connection: PartnerConnection, actor: Any = None) -> OutboundJob:
    """Queue a full menu push. Our own item and modifier ids become the provider's external ids,
    so orders that come back map straight onto the menu."""
    if connection.provider not in DELIVERY_PROVIDERS:
        raise errors.ValidationError("Menu sync is only for delivery providers.")
    if not connection.enabled:
        raise errors.BusinessRuleViolation("Enable this connection first.", code="not_enabled")
    catalog = menu.catalog_for_location(connection.location, at=timezone.now())
    for item in catalog.items:
        mapping = _ensure_mapping(connection, "item", str(item.id), item.name)
        if mapping.item_id is None:
            mapping.item_id = item.id
            mapping.save(update_fields=["item", "updated_at"])
    for group in catalog.modifier_groups:
        for opt in group.options:
            mapping = _ensure_mapping(connection, "option", str(opt.id), opt.name)
            if mapping.option_id is None:
                mapping.option_id = opt.id
                mapping.save(update_fields=["option", "updated_at"])
    _audit(connection, actor, "partners.menu_sync_requested")
    return enqueue_job(connection, JobKind.MENU)


def on_item_availability(*, location_id: UUID, item_id: UUID, is_86d: bool) -> int:
    """An 86 (or un-86) at a location is pushed to every enabled delivery connection there."""
    queued = 0
    for connection in selectors.delivery_connections(location_id):
        mapping = ExternalMapping.objects.filter(
            organization_id=connection.organization_id,
            connection=connection,
            kind="item",
            item_id=item_id,
        ).first()
        if mapping is None:
            continue
        enqueue_job(
            connection,
            JobKind.AVAILABILITY,
            {"external_item_id": mapping.external_id, "available": not is_86d},
        )
        queued += 1
    return queued


# --- Signed request replay protection ------------------------------------------------------------


def claim_nonce(*, connection: PartnerConnection, nonce: str) -> bool:
    """True the first time a signed request's nonce is seen for this connection."""
    try:
        with transaction.atomic():
            SignedNonce.objects.create(connection=connection, nonce=nonce)
    except IntegrityError:
        return False
    return True


def purge_nonces(*, now: datetime | None = None) -> int:
    """Drop nonces older than the signature tolerance window (they can no longer be replayed)."""
    from apps.integrations.signing import TOLERANCE_SECONDS

    cutoff = (now or timezone.now()) - timedelta(seconds=TOLERANCE_SECONDS * 2)
    deleted, _ = SignedNonce.objects.filter(created_at__lt=cutoff).delete()
    return int(deleted)


def order_summary(order: DeliveryOrder) -> dict[str, Any]:
    return asdict(_parsed(order))


def check_total(order: DeliveryOrder) -> int | None:
    check = order.check_ref
    return int(check.total) if check is not None else None
