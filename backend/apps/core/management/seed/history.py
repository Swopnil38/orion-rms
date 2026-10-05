"""Opt-in Demo Bistro trading history (`seed_demo --history`).

Replays weeks of service through the real services (open check, add items with modifiers, send,
discount/comp/void, pay by card or cash, close, refund, clock in/out, waste, stock deliveries)
with the clock frozen at each historical moment, so every timestamp, business day, ledger entry,
visit and loyalty point is exactly what the app would have written on that day. Nothing here
writes to an append-only table except through its service.

Deterministic: one ``random.Random(SEED)`` drives every choice. Idempotent: checks carry
``external_ref == MARKER``; when any exist the history is left alone. The window always ends
yesterday so "today" stays empty for the e2e specs and live service.
"""

from __future__ import annotations

import logging
import random
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

from django.db import connection, transaction
from django.test import override_settings
from django.utils import timezone
from freezegun import freeze_time

from apps.accounts import selectors as accounts
from apps.core import events, realtime
from apps.core.time import business_day
from apps.engagement.models import Feedback
from apps.guests import services as guests
from apps.intelligence import atlas
from apps.intelligence.pulse import rules as pulse
from apps.intelligence.sage import engineering as sage
from apps.intelligence.vanguard import schedule as vanguard
from apps.inventory import selectors as inventory_selectors
from apps.inventory import services as inventory
from apps.inventory.models import IngredientStock, MovementKind, StockMovement, WasteReason
from apps.kitchen import selectors as kitchen_selectors
from apps.kitchen import services as kitchen
from apps.menu import selectors as menu_selectors
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.models import Check, CheckMode
from apps.payments import services as payments
from apps.payments.models import Payment
from apps.staff import services as staff

MARKER = "demo-history"
SEED = 20260101
READER = "tmr_fake_1"

# Checks per business day, Monday first (jittered +-12 percent, clamped to 40..160).
DAY_VOLUME = (40, 42, 46, 54, 100, 124, 76)
# Opening hour (local) -> relative weight: a lunch peak around 12-13 and a dinner peak 19-20.
HOUR_WEIGHTS = {
    11: 2,
    12: 8,
    13: 6,
    14: 2,
    15: 1,
    16: 1,
    17: 3,
    18: 7,
    19: 11,
    20: 9,
    21: 3,
}
PARTY_WEIGHTS = {1: 12, 2: 40, 3: 14, 4: 22, 5: 6, 6: 6}
ITEM_WEIGHTS = {
    "Bistro burger": 9,
    "Ribeye steak": 4,
    "Fish & chips": 5,
    "Mushroom risotto": 3,
    "Roast chicken": 4,
    "Tomato soup": 3,
    "Crispy calamari": 5,
    "Caesar salad": 4,
    "Hummus & flatbread": 2,
    "Chocolate fondant": 3,
    "Lemon tart": 2,
    "Sorbet": 1,
    "Lemonade": 4,
    "Espresso": 3,
    "House red (glass)": 5,
    "Draft lager": 6,
}
FIRST_NAMES = [
    "Amara",
    "Ben",
    "Chloe",
    "Dev",
    "Elena",
    "Farid",
    "Greta",
    "Hugo",
    "Isla",
    "Jonas",
    "Kira",
    "Leo",
    "Mina",
    "Nico",
    "Orla",
    "Pavel",
    "Quinn",
    "Rosa",
    "Sven",
    "Tara",
    "Uma",
    "Viktor",
    "Wren",
    "Xavi",
    "Yara",
    "Zane",
    "Anika",
    "Bruno",
    "Carla",
    "Dario",
    "Esme",
    "Felix",
]
LAST_NAMES = [
    "Adler",
    "Brandt",
    "Castro",
    "Dubois",
    "Evans",
    "Fischer",
    "Gomez",
    "Haas",
    "Ito",
    "Jensen",
    "Khan",
    "Lund",
    "Moreau",
    "Novak",
    "Okafor",
    "Petrov",
    "Quist",
    "Rossi",
    "Silva",
    "Tanaka",
    "Ueda",
    "Vega",
    "Weber",
    "Yilmaz",
    "Zhou",
    "Alvarez",
    "Bianchi",
    "Cohen",
    "Duarte",
    "Eklund",
    "Ferrari",
    "Gupta",
]
COMMENTS = {
    5: ["Loved it, we will be back.", "Best burger in town.", "", ""],
    4: ["Great food, a little loud.", "Lovely service.", ""],
    3: ["Fine, but the wait was long."],
    2: ["Slow kitchen on a busy night."],
}
# One entry per working role: (user local part, role, start hour, end hour, days of week or None)
ROTA: tuple[tuple[str, str, float, float, tuple[int, ...] | None], ...] = (
    ("server", "server", 16, 23, None),
    ("server2", "server", 11, 17, None),
    ("server2", "server", 17, 23, (4, 5)),
    ("cook", "cook", 15, 23, None),
    ("chef", "chef", 11, 21, None),
    ("cashier", "cashier", 11, 19, None),
    ("host", "host", 16, 22, (1, 2, 3, 4, 5, 6)),
    ("shift", "shift_manager", 15, 23, None),
    ("staff", "staff", 11, 17, None),
)
WASTE_REASONS = (
    WasteReason.SPOILED,
    WasteReason.DROPPED,
    WasteReason.OVERPRODUCTION,
    WasteReason.RETURNED,
)


@dataclass
class _Ctx:
    org: Any
    location: Any
    rng: random.Random
    tz: ZoneInfo
    clock: Any
    gm: Any
    servers: list[Any]
    cashier: Any
    items: list[Any]
    weights: list[int]
    plans: dict[Any, list[dict[str, Any]]]
    discounts: dict[str, Any]
    guest_ids: list[Any]
    guest_weights: list[int]
    counts: Counter[str] = field(default_factory=Counter)
    refund_targets: list[tuple[Any, date]] = field(default_factory=list)


def _at(ctx: _Ctx, day: date, hour: float) -> datetime:
    whole = int(hour)
    return datetime.combine(day, time(whole, int((hour - whole) * 60)), ctx.tz)


def _move(ctx: _Ctx, moment: datetime) -> None:
    ctx.clock.move_to(moment.astimezone(ZoneInfo("UTC")))


def _pick_hour(rng: random.Random) -> float:
    hour = rng.choices(list(HOUR_WEIGHTS), weights=list(HOUR_WEIGHTS.values()))[0]
    return hour + rng.random() * 0.98


# --- Orders ------------------------------------------------------------------------------------


def _modifier_plan(item: Any) -> list[dict[str, Any]]:
    """Per item: its modifier groups as (min, max, option ids), read once."""
    groups = []
    for link in item.modifier_links.select_related("group").all():
        group = link.group
        options = list(group.options.all())
        groups.append(
            {
                "min": group.min_select,
                "max": max(group.max_select, 1),
                "options": [str(o.id) for o in options],
            }
        )
    return groups


def _modifiers(ctx: _Ctx, item: Any) -> list[dict[str, Any]]:
    chosen: list[dict[str, Any]] = []
    for group in ctx.plans[item.id]:
        optional_pick = 1 if ctx.rng.random() < 0.3 else 0
        count = group["min"] if group["min"] >= 1 else optional_pick
        for option_id in ctx.rng.sample(group["options"], min(count, len(group["options"]))):
            chosen.append({"option_id": option_id})
    return chosen


def _lines(ctx: _Ctx, party: int, counter: bool) -> list[dict[str, Any]]:
    """What a party orders: roughly a main and a drink each, starters and desserts to share."""
    by_course: dict[str, list[tuple[Any, int]]] = {}
    for item, weight in zip(ctx.items, ctx.weights, strict=True):
        by_course.setdefault(item.course, []).append((item, weight))

    def pick(course: str) -> Any:
        rows = by_course[course]
        return ctx.rng.choices([r[0] for r in rows], weights=[r[1] for r in rows])[0]

    lines: list[dict[str, Any]] = []
    for seat in range(1, party + 1):
        wants = ["main", "drink"] if not counter else ["main"]
        if not counter and ctx.rng.random() < 0.35:
            wants.append("starter")
        if not counter and ctx.rng.random() < 0.3:
            wants.append("dessert")
        if counter and ctx.rng.random() < 0.6:
            wants.append("drink")
        for course in wants:
            item = pick(course)
            lines.append(
                {
                    "item_id": item.id,
                    "quantity": 1,
                    "seat": seat if not counter else 0,
                    "modifiers": _modifiers(ctx, item),
                }
            )
    return lines


def _pay(ctx: _Ctx, check: Check, server: Any, counter: bool) -> list[Payment]:
    """Settle the whole balance: one tender, or a card/cash split for bigger parties."""
    total = int(check.total)
    rng = ctx.rng
    parts = [total]
    if check.covers >= 4 and total >= 4000 and rng.random() < 0.3:
        first = (total // 2 // 100) * 100
        parts = [first, total - first]
    made: list[Payment] = []
    for amount in parts:
        if amount <= 0:
            continue
        if rng.random() < 0.72:
            tip = (
                round(amount * rng.uniform(0.15, 0.22))
                if not counter
                else (round(amount * rng.uniform(0.10, 0.18)) if rng.random() < 0.6 else 0)
            )
            made.append(
                payments.start_card_payment(
                    location=ctx.location,
                    check_id=check.id,
                    amount=amount,
                    tip=int(tip),
                    actor=server,
                    reader_id=READER,
                )
            )
        else:
            tip = round(amount * rng.uniform(0.10, 0.18)) if rng.random() < 0.5 else 0
            owed = amount + tip
            tendered = ((owed + 499) // 500) * 500 if rng.random() < 0.7 else owed
            made.append(
                payments.pay_cash(
                    location=ctx.location,
                    check_id=check.id,
                    amount=amount,
                    tip=int(tip),
                    tendered=tendered,
                    actor=server,
                )
            )
    return made


def _one_check(ctx: _Ctx, day: date, opened: float, guest_id: Any) -> None:
    rng = ctx.rng
    counter = rng.random() < (0.30 if opened < 15 else 0.15)
    party = (
        rng.choices([1, 2], weights=[75, 25])[0]
        if counter
        else rng.choices(list(PARTY_WEIGHTS), weights=list(PARTY_WEIGHTS.values()))[0]
    )
    server = ctx.cashier if counter else rng.choice(ctx.servers)
    gm = ctx.gm
    _move(ctx, _at(ctx, day, opened))
    check = orders.open_check(
        location=ctx.location,
        actor=server,
        mode=CheckMode.COUNTER if counter else CheckMode.TABLE,
        table_label=""
        if counter
        else rng.choice(
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "P1", "P2", "P3", "P4"]
        ),
        covers=party,
        guest_id=guest_id,
        external_ref=MARKER,
    )
    ctx.clock.tick(timedelta(minutes=rng.randint(2, 6)))
    check = orders.add_items(check=check, items=_lines(ctx, party, counter), actor=server)
    if not counter:
        ctx.clock.tick(timedelta(minutes=1))
        check = orders.send_items(check=check, actor=server)
    lines = list(orders_selectors.checks_with_lines(ctx.location).get(pk=check.pk).items.all())

    # Adjustments, always by the GM who holds the permissions (no approval tokens).
    roll = rng.random()
    if not counter and roll < 0.015 and len(lines) > 1:
        victim = rng.choice(lines)
        check = orders.void_item(
            item=victim,
            actor=gm,
            reason=rng.choice(["Kitchen error", "Guest changed mind", "86'd after send"]),
            was_made=rng.random() < 0.4,
        )
        ctx.counts["voids"] += 1
    elif roll < 0.027:
        target = rng.choice(lines)
        check = orders.apply_discount(
            check=check,
            actor=gm,
            comp=True,
            item_id=target.id,
            reason=rng.choice(["Service recovery", "Birthday", "Manager guest"]),
        )
        ctx.counts["comps"] += 1
    elif roll < 0.08:
        name = rng.choice(["Happy hour 20%", "$5 off", "Staff meal 50%"])
        if name == "Happy hour 20%" and not 16 <= opened < 18.5:
            name = "$5 off"
        check = orders.apply_discount(check=check, actor=gm, discount_id=ctx.discounts[name].id)
        ctx.counts["discounts"] += 1

    dwell = rng.randint(6, 14) if counter else int(30 + party * 6 + rng.randint(10, 45))
    if not counter:
        dwell -= _bump_kitchen(ctx, check.id)
    ctx.clock.tick(timedelta(minutes=dwell))
    check = orders_selectors.get_check(ctx.location, check.id)
    made = _pay(ctx, check, server, counter) if int(check.total) > 0 else []
    check = orders.close_check(
        check=orders_selectors.get_check(ctx.location, check.id), actor=server
    )
    if counter:
        _bump_kitchen(ctx, check.id)
        kitchen.collect_order(location=ctx.location, check_id=check.id, actor=server)
    ctx.counts["checks"] += 1
    ctx.counts["payments"] += len(made)
    if guest_id is not None:
        ctx.counts["guest_checks"] += 1
    card = [p for p in made if p.tender == "card"]
    if card:
        ctx.refund_targets.append((card[0], day))


def _bump_kitchen(ctx: _Ctx, check_id: Any) -> int:
    """The line cooks bump their tickets, then expo; returns the minutes that took."""
    tickets = list(
        kitchen_selectors.tickets(ctx.location)
        .filter(check_ref_id=check_id)
        .select_related("station")
        .order_by("station__is_expo", "created_at")
    )
    spent = 0
    for n, ticket in enumerate(tickets):
        minutes = ctx.rng.randint(6, 14) if n == 0 else ctx.rng.randint(0, 3)
        ctx.clock.tick(timedelta(minutes=minutes))
        spent += minutes
        kitchen.bump_ticket(ticket=ticket)
        ctx.counts["tickets"] += 1
    return spent


def _restock(ctx: _Ctx, day: date, usage: Counter[Any]) -> None:
    """A weekly delivery bringing each ingredient to par plus a margin over last week's use.

    The first week has no history, so it gets a generous starter order (opening stock is only
    about a day of trade); this also keeps the auto-86 on zero stock from firing mid-history.
    """
    _move(ctx, _at(ctx, day, 8))
    stock = {s.ingredient_id: s for s in IngredientStock.objects.filter(location=ctx.location)}
    for ingredient in inventory_selectors.ingredients(ctx.org):
        row = stock.get(ingredient.id)
        if row is None:
            continue
        if usage:
            used = usage.get(ingredient.id) or Decimal(0)
            quantity = row.par_level + used * Decimal("1.3") - row.on_hand
        else:
            quantity = max(row.on_hand, row.par_level) * 14
        if quantity <= 0:
            continue
        with transaction.atomic():
            inventory.post_movement(
                location=ctx.location,
                ingredient=ingredient,
                kind=MovementKind.RECEIVE,
                quantity=quantity.quantize(Decimal("0.001")),
                source_type=MARKER,
                source_id=day.isoformat(),
                reason="Weekly delivery",
                dedupe_key=f"{MARKER}:receive:{ingredient.id}:{day}",
                actor=ctx.gm,
            )
        ctx.counts["deliveries"] += 1


# --- Day-level pieces --------------------------------------------------------------------------


def _staff_hours(ctx: _Ctx, day: date, members: dict[str, Any]) -> None:
    rng = ctx.rng
    for local, role, start, end, weekdays in ROTA:
        user = members.get(local)
        if user is None or (weekdays is not None and day.weekday() not in weekdays):
            continue
        if day.weekday() == 0 and role in ("host", "cook"):
            continue  # a quiet Monday runs lean
        clock_in = _at(ctx, day, start) + timedelta(minutes=rng.randint(-8, 6))
        clock_out = _at(ctx, day, end) + timedelta(minutes=rng.randint(-5, 25))
        _move(ctx, clock_out)
        staff.add_entry(
            location=ctx.location,
            user_id=user.pk,
            role=role,
            clock_in=clock_in,
            clock_out=clock_out,
            reason="Demo history",
            actor=ctx.gm,
        )
        ctx.counts["time_entries"] += 1


def _waste(ctx: _Ctx, day: date, ingredients: list[Any]) -> None:
    rng = ctx.rng
    for _ in range(rng.choice([0, 1, 1, 2])):
        ingredient = rng.choice(ingredients)
        _move(ctx, _at(ctx, day, rng.choice([15.5, 22.5])))
        # Small amounts: a few percent of a typical delivery line, in base units.
        quantity = Decimal(rng.randint(2, 12)) * (
            Decimal(1) if ingredient.base_unit == "each" else Decimal(50)
        )
        inventory.log_waste(
            location=ctx.location,
            reason=rng.choice(WASTE_REASONS),
            quantity=quantity,
            ingredient_id=ingredient.id,
            note="",
            actor=ctx.gm,
        )
        ctx.counts["waste_logs"] += 1


def _drawer(ctx: _Ctx, day: date, *, opening: bool) -> Any:
    from apps.payments import selectors as pay_selectors

    drawers = list(pay_selectors.drawers(ctx.location))
    front = next(d for d in drawers if d.name == "Front drawer")
    if opening:
        _move(ctx, _at(ctx, day, 10.5))
        return payments.open_drawer(
            location=ctx.location, drawer_id=front.id, opening_float=20_000, actor=ctx.cashier
        )
    return None


def _close_drawer(ctx: _Ctx, day: date, session: Any) -> None:
    from apps.payments import selectors as pay_selectors

    _move(ctx, _at(ctx, day, 23.99))
    expected = pay_selectors.expected_cash(session)
    # Leave the float in; the count is occasionally a little over or short.
    counted = expected + ctx.rng.choice([0, 0, 0, 0, -200, 100, -500])
    payments.close_drawer(session=session, counted_cash=max(counted, 0), actor=ctx.cashier)


def _refunds(ctx: _Ctx) -> None:
    """Two card refunds shortly after service: a partial one and a full one."""
    pool = [
        p
        for p, _ in ctx.refund_targets
        if p.succeeded_at and p.succeeded_at.astimezone(ctx.tz).hour < 22
    ]
    if len(pool) < 2:
        return
    for number, target in enumerate(ctx.rng.sample(pool, 2)):
        payment = Payment.objects.get(pk=target.pk)
        _move(ctx, (payment.succeeded_at or ctx.clock()) + timedelta(minutes=25))
        if number == 0:
            amount, tip_amount, reason = max(int(payment.amount) // 3, 1), 0, "Quality complaint"
        else:
            amount, tip_amount, reason = int(payment.amount), int(payment.tip), "Overcharged"
        payments.refund(
            payment=payment, amount=amount, tip_amount=tip_amount, reason=reason, actor=ctx.gm
        )
        ctx.counts["refunds"] += 1


def _feedback(ctx: _Ctx, until: datetime) -> None:
    """Surveys queued for guest checks: about a third answered, the rest closed quietly so a
    worker never mails demo guests. Nothing is dated after ``until`` (end of yesterday)."""
    rng = ctx.rng
    rows = list(
        Feedback.objects.filter(
            organization=ctx.org, status="pending", location=ctx.location, check_id__isnull=False
        ).order_by("send_after")
    )
    for row in rows:
        if rng.random() < 0.35 and row.send_after < until:
            rating = rng.choices([5, 4, 3, 2], weights=[50, 30, 12, 8])[0]
            row.status = "answered"
            row.rating = rating
            row.comment = rng.choice(COMMENTS[rating])
            row.sent_at = row.send_after
            row.answered_at = min(row.send_after + timedelta(hours=rng.randint(1, 20)), until)
            ctx.counts["feedback"] += 1
        else:
            row.status = "skipped"
            row.skip_reason = MARKER
        row.save()


# --- Entry point -------------------------------------------------------------------------------


# Old events must not reach live screens, outbound webhooks or delivery partners.
MUTED_HANDLERS = ("apps.publicapi", "apps.display", "apps.partners")


@contextmanager
def _offline_side_effects() -> Iterator[None]:
    """Run queued work inline (so stock, points and surveys land at the frozen time, not whenever
    a worker wakes) and silence live POS pushes for events that are weeks old."""
    from config.celery import app

    quiet = {
        event: [h for h in handlers if not h.__module__.startswith(MUTED_HANDLERS)]
        for event, handlers in events._handlers.items()
    }
    previous = app.conf.task_always_eager
    app.conf.task_always_eager = True
    with connection.cursor() as cursor:
        # Thousands of small commits: do not wait for each fsync (a crash just loses the seed).
        cursor.execute("SET synchronous_commit TO OFF")
    trace_log = logging.getLogger("celery.app.trace")
    level = trace_log.level
    trace_log.setLevel(logging.WARNING)
    try:
        with (
            mock.patch.object(realtime, "broadcast"),
            mock.patch.dict(events._handlers, quiet),
            override_settings(DEBUG=False),  # no per-query logging for tens of thousands of queries
        ):
            yield
    finally:
        trace_log.setLevel(level)
        app.conf.task_always_eager = previous


def has_history(location: Any) -> bool:
    return Check.objects.filter(location=location, external_ref=MARKER).exists()


def seed_history(org: Any, location: Any, *, days: int = 28, seed: int = SEED) -> Counter[str]:
    """Create ``days`` of closed trading ending yesterday. Returns what was created."""
    if has_history(location):
        return Counter()
    now = timezone.now()
    tz = ZoneInfo(location.timezone)
    yesterday = business_day(location, now) - timedelta(days=1)
    first = yesterday - timedelta(days=days - 1)
    rng = random.Random(seed)  # noqa: S311 - demo data, not security

    members = {m.user.email.split("@")[0]: m.user for m in accounts.staff_at_location(location)}
    gm = members.get("gm")
    cashier = members.get("cashier")
    servers = [u for k, u in members.items() if k.startswith("server")]
    if gm is None or cashier is None or not servers:
        raise RuntimeError("Run the default seed first: the demo staff are missing.")
    items = [i for i in menu_selectors.items(org) if i.name in ITEM_WEIGHTS]
    if not items:
        raise RuntimeError("Run the default seed first: the demo menu is missing.")
    ingredients = list(inventory_selectors.ingredients(org))

    with (
        _offline_side_effects(),
        freeze_time(_to_utc(datetime.combine(first, time(7), tz))) as clock,
    ):
        ctx = _Ctx(
            org=org,
            location=location,
            rng=rng,
            tz=tz,
            clock=clock,
            gm=gm,
            servers=servers,
            cashier=cashier,
            items=items,
            weights=[ITEM_WEIGHTS[i.name] for i in items],
            plans={i.id: _modifier_plan(i) for i in items},
            discounts={d.name: d for d in orders_selectors.discounts(org)},
            guest_ids=[],
            guest_weights=[],
        )
        # Guests who visit through the window: a few regulars and a long tail.
        for n in range(32):
            guest = guests.create_guest(
                organization=org,
                data={
                    "first_name": FIRST_NAMES[n],
                    "last_name": LAST_NAMES[(n * 7) % len(LAST_NAMES)],
                    "phone": f"+1555020{n:04d}",
                    "email": f"{FIRST_NAMES[n].lower()}.{n}@example.com",
                    "marketing_consent": n % 3 != 0,
                },
            )
            ctx.guest_ids.append(guest.id)
            ctx.guest_weights.append(max(12 - n, 1))
            ctx.counts["guests"] += 1

        usage: Counter[Any] = Counter()
        for offset in range(days):
            day = first + timedelta(days=offset)
            volume = DAY_VOLUME[day.weekday()] * rng.uniform(0.88, 1.12)
            count = min(max(round(volume), 40), 160)
            if offset % 7 == 0:
                _restock(ctx, day, usage)
                usage = Counter()
            session = _drawer(ctx, day, opening=True)
            opens = sorted(_pick_hour(rng) for _ in range(count))
            for opened in opens:
                guest_id = None
                if rng.random() < 0.14:
                    guest_id = rng.choices(ctx.guest_ids, weights=ctx.guest_weights)[0]
                _one_check(ctx, day, opened, guest_id)
            _staff_hours(ctx, day, members)
            _waste(ctx, day, ingredients)
            _close_drawer(ctx, day, session)
            usage += _day_usage(ctx, day)
        _refunds(ctx)
        end = _at(ctx, yesterday, 23.99)
        _move(ctx, end)
        _feedback(ctx, end)
        ctx.counts["days"] = days

    # Refresh the intelligence run on the real history (idempotent by dedupe key).
    today = business_day(location, timezone.now())
    atlas.generate(location, today)
    vanguard.staffing_warnings(location, today)
    sage.generate(location, today)
    pulse.generate(location, today)
    return ctx.counts


def _to_utc(moment: datetime) -> datetime:
    return moment.astimezone(ZoneInfo("UTC"))


def _day_usage(ctx: _Ctx, day: date) -> Counter[Any]:
    from django.db.models import Sum

    rows = (
        StockMovement.objects.filter(
            location=ctx.location,
            kind=MovementKind.SALE,
            created_at__gte=_at(ctx, day, 0),
            created_at__lt=_at(ctx, day + timedelta(days=1), 0),
        )
        .values("ingredient_id")
        .annotate(total=Sum("quantity"))
    )
    return Counter({r["ingredient_id"]: -r["total"] for r in rows if r["total"]})
