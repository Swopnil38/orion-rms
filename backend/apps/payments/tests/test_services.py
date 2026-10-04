"""POS-04, POS-07, POS-08 acceptance criteria at the service layer."""

from __future__ import annotations

import pytest
from django.db import ProgrammingError, connection, transaction

from apps.accounts import permissions as perms
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.core.ids import uuid7
from apps.integrations import registry
from apps.integrations.stripe_gateway import FAKE_DECLINE_READER, Intent
from apps.menu.tests.factories import make_menu
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.tests.factories import approval
from apps.payments import selectors, services
from apps.payments.models import DrawerMovement, PaymentEntry, PaymentStatus

from .factories import open_drawer, ready_check

pytestmark = pytest.mark.django_db
READER = "tmr_fake_1"


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def _reload(tenant, check):
    return orders_selectors.get_check(tenant.location, check.id)


# --- Cards -------------------------------------------------------------------------------------


def test_pos04_card_payment_then_close(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)  # 895 + 8.75% tax = 973
    assert check.total == 973
    payment = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tip=180,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    assert payment.status == PaymentStatus.SUCCEEDED
    assert (payment.card_brand, payment.card_last4) == ("visa", "4242")
    check = _reload(tenant_a, check)
    assert (check.paid_total, check.tip_total, check.balance_due) == (973, 180, 0)
    gateway = registry.fake_gateway()
    assert gateway.intents[payment.provider_intent_id]["amount"] == 973 + 180
    orders.close_check(check=check, actor=tenant_a.user("server"))
    entry = PaymentEntry.objects.get(payment=payment)
    assert (entry.amount, entry.tip, entry.kind) == (973, 180, "charge")


def test_pos04_retry_with_same_id_never_double_charges(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)
    client_id = uuid7()
    kwargs = {
        "location": tenant_a.location,
        "check_id": check.id,
        "amount": 500,
        "actor": tenant_a.user("server"),
        "reader_id": READER,
        "client_id": client_id,
    }
    first = services.start_card_payment(**kwargs)
    second = services.start_card_payment(**kwargs)
    assert first.id == second.id == client_id
    assert _reload(tenant_a, check).paid_total == 500
    assert PaymentEntry.objects.filter(payment_id=client_id).count() == 1


def test_declined_card_leaves_balance_and_can_retry(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)
    declined = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=FAKE_DECLINE_READER,
    )
    assert declined.status == PaymentStatus.FAILED and declined.failure_code == "card_declined"
    assert _reload(tenant_a, check).paid_total == 0
    retry = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    assert retry.status == PaymentStatus.SUCCEEDED


def test_gateway_outage_fails_payment_cleanly(tenant_a, menu, monkeypatch) -> None:
    check = ready_check(tenant_a, menu)

    def boom(**kwargs):
        raise ConnectionError("down")

    monkeypatch.setattr(registry.fake_gateway(), "create_intent", boom)
    payment = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    assert payment.status == PaymentStatus.FAILED
    assert payment.failure_code == "gateway_unavailable"


def test_pending_payment_reserves_balance(tenant_a, menu, monkeypatch) -> None:
    check = ready_check(tenant_a, menu)
    monkeypatch.setattr(
        registry.fake_gateway(),
        "process_on_reader",
        lambda **kw: Intent(id=kw["intent_id"], status="processing"),
    )
    pending = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    assert pending.status == PaymentStatus.PENDING
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.start_card_payment(
            location=tenant_a.location,
            check_id=check.id,
            amount=1,
            actor=tenant_a.user("server"),
            reader_id=READER,
        )
    assert exc.value.code == "overpayment"
    canceled = services.cancel_payment(payment=pending)
    assert canceled.status == PaymentStatus.CANCELED


def test_stripe_webhook_event_completes_pending_payment_once(tenant_a, menu, monkeypatch) -> None:
    check = ready_check(tenant_a, menu)
    monkeypatch.setattr(
        registry.fake_gateway(),
        "process_on_reader",
        lambda **kw: Intent(id=kw["intent_id"], status="processing"),
    )
    pending = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    event = {
        "id": "evt_1",
        "type": "payment_intent.succeeded",
        "data": {
            "object": {
                "id": pending.provider_intent_id,
                "latest_charge": {
                    "payment_method_details": {
                        "card_present": {"brand": "mastercard", "last4": "4444"}
                    }
                },
            }
        },
    }
    done = services.record_stripe_event(event)
    assert done is not None and done.status == PaymentStatus.SUCCEEDED
    assert done.card_last4 == "4444"
    services.record_stripe_event(event)  # replay
    assert _reload(tenant_a, check).paid_total == check.total


def test_card_success_after_check_changed_is_still_recorded(tenant_a, menu, monkeypatch) -> None:
    """Money the gateway captured is never dropped; the check then needs a refund."""
    check = ready_check(tenant_a, menu, sent=False)
    monkeypatch.setattr(
        registry.fake_gateway(),
        "process_on_reader",
        lambda **kw: Intent(id=kw["intent_id"], status="processing"),
    )
    pending = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=check.total,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    soda = check.items.get(name="Soda")
    orders.void_item(item=soda, actor=tenant_a.user("server"))  # unsent: total drops
    services.apply_intent(
        payment_id=pending.id, intent=Intent(id=pending.provider_intent_id, status="succeeded")
    )
    check = _reload(tenant_a, check)
    assert check.balance_due < 0
    with pytest.raises(errors.BusinessRuleViolation):
        orders.close_check(check=check, actor=tenant_a.user("server"))


# --- Cash and drawers --------------------------------------------------------------------------


def test_pos04_cash_with_change_needs_open_drawer(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)
    cashier = tenant_a.user("cashier")
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.pay_cash(
            location=tenant_a.location, check_id=check.id, amount=973, tendered=2000, actor=cashier
        )
    assert exc.value.code == "no_open_drawer"
    session = open_drawer(tenant_a)
    with pytest.raises(errors.ValidationError):
        services.pay_cash(
            location=tenant_a.location, check_id=check.id, amount=973, tendered=900, actor=cashier
        )
    payment = services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tip=27,
        tendered=2000,
        actor=cashier,
    )
    assert payment.change_given == 1000
    assert selectors.expected_cash(session) == 20_000 + 1000


def test_pos04_split_card_and_cash_partial_payments(tenant_a, menu) -> None:
    open_drawer(tenant_a)
    check = ready_check(tenant_a, menu)
    parts = selectors.split(tenant_a.location, check.id, by="even", ways=2)
    assert [p.amount for p in parts] == [487, 486]
    services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=parts[0].amount,
        actor=tenant_a.user("server"),
        reader_id=READER,
    )
    remaining = selectors.split(tenant_a.location, check.id, by="even", ways=1)
    assert remaining[0].amount == 486
    services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=486,
        tendered=500,
        actor=tenant_a.user("server"),
    )
    check = orders.close_check(check=_reload(tenant_a, check), actor=tenant_a.user("server"))
    assert check.status == "closed"


def test_split_by_seat_spreads_shared_items(tenant_a, menu) -> None:
    server = tenant_a.user("server")
    check = orders.open_check(location=tenant_a.location, actor=server)
    check = orders.add_items(
        check=check,
        items=[
            {"item_id": menu.soda.id, "seat": 1},
            {"item_id": menu.soda.id, "seat": 2},
            {"item_id": menu.fries.id, "seat": 0},
        ],
        actor=server,
    )
    parts = selectors.split(tenant_a.location, check.id, by="seat")
    assert sum(p.amount for p in parts) == check.total
    assert [p.seat for p in parts] == [1, 2]
    by_items = selectors.split(
        tenant_a.location,
        check.id,
        by="items",
        item_ids=[check.items.get(seat=1).id],
    )
    assert by_items[0].amount == 326  # 300 + 26 tax


def test_tip_options_use_pre_tax_amount(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)
    options = selectors.tip_options(tenant_a.location, check)
    assert [(o.percent_bp, o.amount) for o in options] == [(1800, 161), (2000, 179), (2200, 197)]


def test_pos08_blind_close_over_short(tenant_a, menu) -> None:
    session = open_drawer(tenant_a, 10_000)
    manager = tenant_a.user("shift_manager")
    check = ready_check(tenant_a, menu)
    services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tendered=1000,
        actor=tenant_a.user("cashier"),
    )
    services.pay_in_out(session=session, kind="pay_in", amount=5000, reason="Change", actor=manager)
    with pytest.raises(errors.ValidationError):
        services.pay_in_out(session=session, kind="pay_out", amount=100, reason="", actor=manager)
    services.pay_in_out(
        session=session, kind="pay_out", amount=2000, reason="Supplier cash", actor=manager
    )
    closed = services.close_drawer(session=session, counted_cash=13_900, actor=manager)
    assert closed.expected_cash == 10_000 + 973 + 5000 - 2000
    assert closed.over_short == 13_900 - 13_973
    assert AuditEntry.objects.filter(action="payments.drawer_closed").exists()
    with pytest.raises(errors.InvalidTransition):
        services.close_drawer(session=session, counted_cash=0, actor=manager)


def test_one_open_session_per_drawer(tenant_a) -> None:
    session = open_drawer(tenant_a)
    with pytest.raises(errors.Conflict):
        services.open_drawer(
            location=tenant_a.location,
            drawer_id=session.drawer_id,
            opening_float=0,
            actor=tenant_a.user("gm"),
        )


def test_pay_out_cannot_exceed_drawer(tenant_a) -> None:
    session = open_drawer(tenant_a, 1000)
    with pytest.raises(errors.BusinessRuleViolation):
        services.pay_in_out(
            session=session, kind="pay_out", amount=1001, reason="x", actor=tenant_a.user("gm")
        )


# --- Refunds -----------------------------------------------------------------------------------


def test_pos04_card_refund_needs_manager_and_is_audited(tenant_a, menu) -> None:
    check = ready_check(tenant_a, menu)
    server = tenant_a.user("server")
    payment = services.start_card_payment(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tip=100,
        actor=server,
        reader_id=READER,
    )
    orders.close_check(check=_reload(tenant_a, check), actor=server)
    with pytest.raises(errors.PermissionDenied):
        services.refund(payment=payment, amount=300, reason="Cold food", actor=server)
    token = approval(tenant_a, perms.PAYMENTS_REFUND)
    services.refund(
        payment=payment, amount=300, reason="Cold food", actor=server, approval_token=token
    )
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.PARTIALLY_REFUNDED
    assert registry.fake_gateway().refunds[-1]["amount"] == 300
    assert _reload(tenant_a, check).paid_total == 673
    gm = tenant_a.user("gm")
    with pytest.raises(errors.BusinessRuleViolation):
        services.refund(payment=payment, amount=700, reason="x", actor=gm)
    services.refund(payment=payment, amount=673, tip_amount=100, reason="Rest", actor=gm)
    payment.refresh_from_db()
    assert payment.status == PaymentStatus.REFUNDED
    entries = list(PaymentEntry.objects.filter(payment=payment).values_list("amount", "tip"))
    assert sorted(entries) == [(-673, -100), (-300, 0), (973, 100)]
    assert AuditEntry.objects.filter(action="payments.refunded").count() == 2


def test_cash_refund_comes_out_of_the_drawer(tenant_a, menu) -> None:
    session = open_drawer(tenant_a, 5000)
    check = ready_check(tenant_a, menu)
    payment = services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tendered=973,
        actor=tenant_a.user("cashier"),
    )
    services.refund(payment=payment, amount=973, reason="Wrong order", actor=tenant_a.user("gm"))
    assert selectors.expected_cash(session) == 5000
    assert DrawerMovement.objects.filter(session=session, kind="refund").count() == 1


def test_payment_ledgers_are_append_only(tenant_a, menu) -> None:
    open_drawer(tenant_a)
    check = ready_check(tenant_a, menu)
    services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=100,
        tendered=100,
        actor=tenant_a.user("cashier"),
    )
    for sql in (
        "UPDATE payments_paymententry SET amount = 1",
        "DELETE FROM payments_drawermovement",
    ):
        with (
            pytest.raises(ProgrammingError, match="append-only"),
            transaction.atomic(),
            connection.cursor() as cur,
        ):
            cur.execute(sql)


# --- Receipts ----------------------------------------------------------------------------------


def test_pos07_receipt_text_and_email(tenant_a, menu) -> None:
    from apps.payments.receipts import receipt_data, receipt_text

    open_drawer(tenant_a)
    check = ready_check(tenant_a, menu)
    services.pay_cash(
        location=tenant_a.location,
        check_id=check.id,
        amount=973,
        tendered=1000,
        actor=tenant_a.user("cashier"),
    )
    data = receipt_data(tenant_a.location, check.id)
    text = receipt_text(data)
    assert "Fries" in text and "$9.73" in text and "Change" in text and "$0.27" in text
    assert services.email_receipt(location=tenant_a.location, check_id=check.id, email="a@b.co")
    assert not services.email_receipt(
        location=tenant_a.location, check_id=check.id, email="a@b.co"
    )  # deduplicated
