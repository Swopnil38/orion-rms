from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from apps.guests import services as guests
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.payments import services as payments
from apps.payments.tests.factories import ready_check

READER = "tmr_fake_1"


def make_guest(tenant: Any, **data: Any) -> Any:
    data.setdefault("first_name", "Ada")
    data.setdefault("email", f"{data['first_name'].lower()}@example.com")
    data.setdefault("marketing_consent", True)
    return guests.create_guest(organization=tenant.org, data=data)


def pay_and_close(tenant: Any, check: Any) -> Any:
    check = orders_selectors.get_check(tenant.location, check.id)
    payments.start_card_payment(
        location=tenant.location,
        check_id=check.id,
        amount=check.balance_due,
        tip=0,
        actor=tenant.user("server"),
        reader_id=READER,
    )
    check = orders_selectors.get_check(tenant.location, check.id)
    return orders.close_check(check=check, actor=tenant.user("server"))


def closed_check_for(tenant: Any, menu: Any, guest: Any, capture: Any) -> Any:
    """A paid, closed check (fries + soda: 895 net, 973 with tax) for ``guest``; domain events
    and the tasks they queue run when ``capture`` (django_capture_on_commit_callbacks) exits."""
    check = ready_check(tenant, menu, guest_id=guest.id)
    with capture(execute=True):
        return pay_and_close(tenant, check)


def visit(
    guest: Any, tenant: Any, when: datetime, spend: int = 5000, key: str | None = None
) -> None:
    guests.record_visit(
        guest_id=guest.id,
        location=tenant.location,
        source="check",
        source_id=key or when.isoformat(),
        visited_at=when,
        spend=spend,
    )


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)
