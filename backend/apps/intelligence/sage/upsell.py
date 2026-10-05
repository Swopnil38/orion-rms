"""POS-10: "goes well with" suggestions for the order screen, from co-occurrence on closed checks.

Rule-based and explainable: item B is suggested with item A when B appeared on at least
MIN_SUPPORT of the location's closed checks that had A, and on at least MIN_CONFIDENCE_BP of
them. The pair table is built once per location from the last 90 days and cached, so the
selector the POS calls on every cart change is a cache read plus two small queries.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core import errors
from apps.core.events import publish
from apps.core.time import business_day
from apps.menu import selectors as menu
from apps.orders import selectors as orders

from .. import selectors
from ..events import UpsellAccepted
from ..models import SageSettings, UpsellAcceptance

MODEL_VERSION = "sage-upsell-v1"
WINDOW_DAYS = 90
MIN_SUPPORT = 5  # checks containing both items
MIN_CONFIDENCE_BP = 1500  # B on at least 15% of checks that had A
MAX_PARTNERS = 8  # kept per item in the cache
MAX_SUGGESTIONS = 3
CACHE_SECONDS = 600
MAX_CART_ITEMS = 40

PairTable = dict[str, list[tuple[str, int, int]]]  # item -> [(partner, both, with_item)]


@dataclass
class Suggestion:
    item_id: UUID
    name: str
    price: int
    because_item_id: UUID
    because_name: str
    checks_together: int
    confidence_bp: int
    reason: str


def _key(location: Any) -> str:
    return f"sage-pairs:{location.id}"


def build_pair_table(location: Any, as_of: date) -> PairTable:
    start = as_of - timedelta(days=WINDOW_DAYS)
    on_check: dict[Any, set[UUID]] = defaultdict(set)
    for check_id, item_id in (
        orders.items_between(location, start, as_of + timedelta(days=1))
        .filter(check_ref__status="closed")
        .exclude(status="voided")
        .values_list("check_ref_id", "item_id")
    ):
        on_check[check_id].add(item_id)
    with_item: dict[UUID, int] = defaultdict(int)
    both: dict[tuple[UUID, UUID], int] = defaultdict(int)
    for items in on_check.values():
        for a in items:
            with_item[a] += 1
            for b in items:
                if a != b:
                    both[(a, b)] += 1
    table: dict[UUID, list[tuple[UUID, int, int]]] = defaultdict(list)
    for (a, b), n in both.items():
        if n >= MIN_SUPPORT and n * 10_000 >= MIN_CONFIDENCE_BP * with_item[a]:
            table[a].append((b, n, with_item[a]))
    return {
        str(a): [
            (str(b), n, total)
            for b, n, total in sorted(
                rows, key=lambda r: (-r[1] * 10_000 // r[2], -r[1], str(r[0]))
            )[:MAX_PARTNERS]
        ]
        for a, rows in table.items()
    }


def pair_table(location: Any, *, refresh: bool = False) -> PairTable:
    key = _key(location)
    cached = None if refresh else cache.get(key)
    if cached is not None:
        return cached
    table = build_pair_table(location, business_day(location, timezone.now()))
    cache.set(key, table, CACHE_SECONDS)
    return table


def upsell_enabled(location: Any) -> bool:
    return selectors.upsell_enabled(location)


def suggestions_for(
    location: Any, item_ids: list[UUID], *, limit: int = MAX_SUGGESTIONS
) -> list[Suggestion]:
    """Up to ``limit`` items that sell with what is already on the check: not already there, not
    86'd or inactive, strongest association first. Empty when the location switched it off."""
    if not item_ids or not upsell_enabled(location):
        return []
    in_cart = {str(i) for i in item_ids[:MAX_CART_ITEMS]}
    table = pair_table(location)
    best: dict[str, tuple[int, str, int, int]] = {}  # partner -> (score, because, both, total)
    for a in in_cart:
        for partner, n, total in table.get(a, ()):
            if partner in in_cart:
                continue
            conf = n * 10_000 // total
            prev = best.get(partner)
            if prev is None or conf > prev[0]:
                best[partner] = (conf, a, n, total)
    if not best:
        return []
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], -kv[1][2], kv[0]))
    wanted = {UUID(k) for k, _ in ranked} | {UUID(v[1]) for v in best.values()}
    org = location.organization
    by_id = {i.id: i for i in menu.items(org).filter(pk__in=wanted)}
    settings = menu.item_settings_for_location(location, wanted)
    out: list[Suggestion] = []
    for partner, (conf, because, n, total) in ranked:
        item = by_id.get(UUID(partner))
        base = by_id.get(UUID(because))
        s = settings.get(UUID(partner))
        if item is None or base is None or not item.is_active or (s and s.is_86d):
            continue
        out.append(
            Suggestion(
                item_id=item.id,
                name=item.name,
                price=menu.effective_price(item, s),
                because_item_id=base.id,
                because_name=base.name,
                checks_together=n,
                confidence_bp=conf,
                reason=(
                    f"{conf // 100}% of checks with {base.name} also had {item.name} "
                    f"({n} of {total} in the last {WINDOW_DAYS} days)"
                ),
            )
        )
        if len(out) == limit:
            break
    return out


@transaction.atomic
def set_upsell_enabled(*, location: Any, enabled: bool, actor: Any) -> SageSettings:
    settings, _ = SageSettings.objects.select_for_update().get_or_create(
        location=location, defaults={"organization_id": location.organization_id}
    )
    if settings.upsell_enabled != enabled:
        audit.record(
            organization_id=location.organization_id,
            location_id=location.id,
            actor_id=getattr(actor, "pk", None),
            action="sage.upsell_toggled",
            object_type="location",
            object_id=str(location.id),
            before={"upsell_enabled": settings.upsell_enabled},
            after={"upsell_enabled": enabled},
        )
        settings.upsell_enabled = enabled
        settings.save()
    return settings


def record_acceptance(
    *, location: Any, check_id: UUID, item_id: UUID, suggested_item_id: UUID, actor: Any
) -> tuple[UpsellAcceptance, bool]:
    """The cashier added a suggestion. Idempotent per check, item and suggestion; publishes
    ``UpsellAccepted`` once. Returns (row, created)."""
    if orders.checks(location).filter(pk=check_id).first() is None:
        raise errors.NotFound("Check not found.")
    org = location.organization
    if len(menu.items(org).filter(pk__in=[item_id, suggested_item_id])) != len(
        {item_id, suggested_item_id}
    ):
        raise errors.ValidationError(fields={"suggested_item_id": ["Unknown menu item."]})
    try:
        with transaction.atomic():
            row, created = UpsellAcceptance.objects.get_or_create(
                location=location,
                check_id=check_id,
                item_id=item_id,
                suggested_item_id=suggested_item_id,
                defaults={"organization_id": location.organization_id, "accepted_by": actor},
            )
    except IntegrityError:
        row, created = (
            UpsellAcceptance.objects.get(
                location=location,
                check_id=check_id,
                item_id=item_id,
                suggested_item_id=suggested_item_id,
            ),
            False,
        )
    if created:
        publish(
            UpsellAccepted(
                organization_id=location.organization_id,
                location_id=location.id,
                check_id=check_id,
                item_id=item_id,
                suggested_item_id=suggested_item_id,
            )
        )
    return row, created


__all__ = ["pair_table", "record_acceptance", "set_upsell_enabled", "suggestions_for"]
