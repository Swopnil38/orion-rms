"""POS-04 [R2] house accounts: charge with limit, settle, refund, statement, API."""

from __future__ import annotations

import threading
import uuid
from datetime import date

import pytest
from django.db import ProgrammingError, connection, connections, transaction
from freezegun import freeze_time

from apps.audit.models import AuditEntry
from apps.core import errors
from apps.core.ids import uuid7
from apps.menu.tests.factories import make_menu
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.tests.factories import approval
from apps.payments import selectors, services
from apps.payments.models import HouseAccount, PaymentEntry, PaymentStatus
from apps.reporting import selectors as reporting

from .factories import ready_check

pytestmark = pytest.mark.django_db
TOTAL = 973  # fries + soda with 8.75% tax (see factories.ready_check)


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def account(tenant, *, limit: int = 5_000, name: str = "Acme Corp") -> HouseAccount:
    return services.save_house_account(
        organization=tenant.org,
        data={"name": name, "credit_limit": limit, "contact_name": "Ann", "email": "a@acme.test"},
        actor=tenant.user("gm"),
    )


def charge(tenant, check, acct, amount=TOTAL, *, role="shift_manager", **kwargs):
    return services.charge_house_account(
        location=tenant.location,
        check_id=check.id,
        account_id=acct.id,
        amount=amount,
        actor=tenant.user(role),
        **kwargs,
    )


def _reload(tenant, check):
    return orders_selectors.get_check(tenant.location, check.id)


# --- Charging ------------------------------------------------------------------------------------


def test_pos04_house_charge_pays_check_and_records_ledgers(tenant_a, menu) -> None:
    acct = account(tenant_a)
    check = ready_check(tenant_a, menu)
    payment = charge(tenant_a, check, acct, tip=100)
    assert payment.status == PaymentStatus.SUCCEEDED
    assert payment.tender == "house" and payment.house_account_id == acct.id
    check = orders.close_check(check=_reload(tenant_a, check), actor=tenant_a.user("server"))
    assert check.status == "closed"
    acct.refresh_from_db()
    assert acct.balance == TOTAL + 100  # the tip is charged to the account too
    assert selectors.house_balance_from_ledger(acct) == acct.balance
    entry = PaymentEntry.objects.get(payment=payment)
    assert (entry.tender, entry.amount, entry.tip) == ("house", TOTAL, 100)
    audit = AuditEntry.objects.get(action="payments.house_charged")
    assert audit.after["balance"] == TOTAL + 100
    assert audit.after["approved_by"] == tenant_a.user("shift_manager").pk
    assert "a@acme.test" not in str(AuditEntry.objects.filter(object_type="house_account"))


def test_pos04_house_charge_shows_in_eod_tender_breakdown(tenant_a, menu) -> None:
    acct = account(tenant_a)
    check = ready_check(tenant_a, menu)
    charge(tenant_a, check, acct)
    check = orders.close_check(check=_reload(tenant_a, check), actor=tenant_a.user("server"))
    eod = reporting.end_of_day(tenant_a.location, check.business_day)
    (row,) = [r for r in eod.by_tender if r.tender == "house"]
    assert (row.count, row.amount) == (1, TOTAL)


def test_pos04_house_charge_needs_manager_or_approval(tenant_a, menu) -> None:
    acct = account(tenant_a)
    check = ready_check(tenant_a, menu)
    with pytest.raises(errors.PermissionDenied) as denied:
        charge(tenant_a, check, acct, role="server")
    assert denied.value.code == "approval_required"
    token = approval(tenant_a, "payments.house_charge")
    payment = charge(tenant_a, check, acct, role="server", approval_token=token)
    assert payment.status == PaymentStatus.SUCCEEDED
    audit = AuditEntry.objects.get(action="payments.house_charged")
    assert audit.actor_id == tenant_a.user("server").pk
    assert audit.after["approved_by"] == tenant_a.user("shift_manager").pk


def test_pos04_house_credit_limit_enforced_exactly(tenant_a, menu) -> None:
    acct = account(tenant_a, limit=TOTAL)
    first = ready_check(tenant_a, menu)
    with pytest.raises(errors.BusinessRuleViolation) as over:
        charge(tenant_a, first, acct, tip=1)  # one cent over the limit
    assert over.value.code == "credit_limit_exceeded"
    assert over.value.fields == {"available_credit": [str(TOTAL)]}
    charge(tenant_a, first, acct)  # exactly at the limit is allowed
    second = ready_check(tenant_a, menu)
    with pytest.raises(errors.BusinessRuleViolation) as full:
        charge(tenant_a, second, acct, amount=1)
    assert full.value.fields == {"available_credit": ["0"]}
    acct.refresh_from_db()
    assert acct.balance == TOTAL


def test_pos04_house_zero_limit_and_partial_charge(tenant_a, menu) -> None:
    zero = account(tenant_a, limit=0, name="No credit")
    check = ready_check(tenant_a, menu)
    with pytest.raises(errors.BusinessRuleViolation):
        charge(tenant_a, check, zero, amount=1)
    with pytest.raises(errors.ValidationError):
        charge(tenant_a, check, account(tenant_a), amount=0)
    acct = HouseAccount.objects.get(name="Acme Corp")
    charge(tenant_a, check, acct, amount=500)  # partial: the rest is paid another way
    check = _reload(tenant_a, check)
    assert (check.paid_total, check.balance_due) == (500, TOTAL - 500)
    with pytest.raises(errors.BusinessRuleViolation) as over:
        charge(tenant_a, check, acct, amount=TOTAL)  # more than the balance due
    assert over.value.code == "overpayment"


def test_pos04_house_inactive_account_and_other_org_account(tenant_a, tenant_b, menu) -> None:
    acct = account(tenant_a)
    services.save_house_account(
        organization=tenant_a.org, account=acct, data={"is_active": False}, actor=None
    )
    check = ready_check(tenant_a, menu)
    with pytest.raises(errors.BusinessRuleViolation) as closed:
        charge(tenant_a, check, acct)
    assert closed.value.code == "house_account_inactive"
    foreign = account(tenant_b)
    with pytest.raises(errors.NotFound):
        charge(tenant_a, check, foreign)


def test_pos04_house_charge_replay_with_client_id_charges_once(tenant_a, menu) -> None:
    acct = account(tenant_a)
    check = ready_check(tenant_a, menu)
    client_id = uuid7()
    p1 = charge(tenant_a, check, acct, client_id=client_id)
    p2 = charge(tenant_a, check, acct, client_id=client_id)
    assert p1.id == p2.id == client_id
    acct.refresh_from_db()
    assert acct.balance == TOTAL
    assert selectors.house_entries(acct).count() == 1


@pytest.mark.django_db(transaction=True)
def test_pos04_house_limit_holds_under_concurrent_charges(tenant_a, menu) -> None:
    """Two terminals charge the same account at once; the row lock lets only one through."""
    acct = account(tenant_a, limit=TOTAL + 100)
    checks = [ready_check(tenant_a, menu), ready_check(tenant_a, menu)]
    barrier = threading.Barrier(2)
    results: list[str] = []

    def run(check) -> None:
        try:
            barrier.wait()
            charge(tenant_a, check, acct)
            results.append("ok")
        except errors.BusinessRuleViolation as exc:
            results.append(exc.code)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=(c,)) for c in checks]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["credit_limit_exceeded", "ok"]
    acct.refresh_from_db()
    assert acct.balance == TOTAL == selectors.house_balance_from_ledger(acct)


# --- Refunds and settlements ---------------------------------------------------------------------


def test_pos04_house_refund_credits_the_account(tenant_a, menu) -> None:
    acct = account(tenant_a)
    check = ready_check(tenant_a, menu)
    payment = charge(tenant_a, check, acct, tip=100)
    services.refund(
        payment=payment, amount=300, tip_amount=100, reason="Cold fries", actor=tenant_a.user("gm")
    )
    acct.refresh_from_db()
    assert acct.balance == TOTAL - 300
    assert selectors.house_balance_from_ledger(acct) == acct.balance
    kinds = [e.kind for e in selectors.house_entries(acct)]
    assert kinds == ["charge", "refund"]


def test_pos04_house_settlement_partial_full_and_over(tenant_a, menu) -> None:
    acct = account(tenant_a)
    charge(tenant_a, ready_check(tenant_a, menu), acct)
    gm = tenant_a.user("gm")
    services.record_house_payment(
        location=tenant_a.location, account_id=acct.id, amount=473, method="check", actor=gm
    )
    acct.refresh_from_db()
    assert acct.balance == 500
    with pytest.raises(errors.BusinessRuleViolation) as over:
        services.record_house_payment(
            location=tenant_a.location, account_id=acct.id, amount=501, method="cash", actor=gm
        )
    assert over.value.code == "overpayment"
    with pytest.raises(errors.ValidationError):
        services.record_house_payment(
            location=tenant_a.location, account_id=acct.id, amount=0, method="cash", actor=gm
        )
    with pytest.raises(errors.ValidationError):
        services.record_house_payment(
            location=tenant_a.location, account_id=acct.id, amount=1, method="iou", actor=gm
        )
    client_id = uuid7()
    for _ in range(2):  # replayed settlement is recorded once
        services.record_house_payment(
            location=tenant_a.location,
            account_id=acct.id,
            amount=500,
            method="bank_transfer",
            reference="INV-7",
            actor=gm,
            client_id=client_id,
        )
    acct.refresh_from_db()
    assert acct.balance == 0 == selectors.house_balance_from_ledger(acct)
    assert AuditEntry.objects.filter(action="payments.house_payment_received").count() == 2
    # Settlements are not sales: nothing new in the payment ledger.
    assert PaymentEntry.objects.filter(tender="house").count() == 1


def test_pos04_house_statement_opening_and_closing(tenant_a, menu) -> None:
    acct = account(tenant_a)
    gm = tenant_a.user("gm")
    with freeze_time("2026-09-20 18:00:00"):
        charge(tenant_a, ready_check(tenant_a, menu), acct)
    with freeze_time("2026-10-02 18:00:00"):
        charge(tenant_a, ready_check(tenant_a, menu), acct, amount=400)
        services.record_house_payment(
            location=tenant_a.location, account_id=acct.id, amount=900, method="card", actor=gm
        )
    statement = selectors.house_statement(acct, date(2026, 10, 1), date(2026, 10, 31))
    assert statement.opening_balance == TOTAL
    assert (statement.charges, statement.payments, statement.refunds) == (400, 900, 0)
    assert statement.closing_balance == TOTAL + 400 - 900
    assert [e.kind for e in statement.entries] == ["charge", "payment"]


def test_pos04_house_ledger_is_append_only(tenant_a, menu) -> None:
    acct = account(tenant_a)
    charge(tenant_a, ready_check(tenant_a, menu), acct)
    for sql in (
        "UPDATE payments_houseaccountentry SET amount = 1",
        "DELETE FROM payments_houseaccountentry",
    ):
        with (
            pytest.raises(ProgrammingError, match="append-only"),
            transaction.atomic(),
            connection.cursor() as cur,
        ):
            cur.execute(sql)


def test_pos04_house_account_names_unique_and_limit_not_negative(tenant_a) -> None:
    account(tenant_a)
    with pytest.raises(errors.ValidationError):
        account(tenant_a, name="acme corp")
    with pytest.raises(errors.ValidationError):
        account(tenant_a, name="Other", limit=-1)
    with pytest.raises(errors.ValidationError):
        account(tenant_a, name="  ")


# --- API -----------------------------------------------------------------------------------------


def url(tenant, path: str) -> str:
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def test_pos04_house_api_manage_charge_settle_statement(tenant_a, menu, client_for) -> None:
    gm = client_for(tenant_a.user("gm"))
    created = gm.post(
        url(tenant_a, "house-accounts"),
        {"name": "Acme Corp", "credit_limit": 5000, "email": "ap@acme.test"},
        format="json",
    )
    assert created.status_code == 201, created.content
    acct_id = created.json()["id"]
    assert created.json()["balance"] == {"amount": 0, "currency": "USD"}

    server = client_for(tenant_a.user("server"))
    listed = server.get(url(tenant_a, "house-accounts")).json()
    assert listed == [
        {
            "id": acct_id,
            "name": "Acme Corp",
            "is_active": True,
            "contact_name": None,
            "email": None,
            "phone": None,
            "notes": None,
            "credit_limit": None,
            "balance": None,
            "available_credit": None,
        }
    ]
    check = ready_check(tenant_a, menu)
    body = {"tender": "house", "amount": TOTAL, "house_account_id": acct_id}
    denied = server.post(url(tenant_a, f"checks/{check.id}/payments"), body, format="json", **key())
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "approval_required"
    body["approval_token"] = approval(tenant_a, "payments.house_charge")
    headers = key()
    r1 = server.post(url(tenant_a, f"checks/{check.id}/payments"), body, format="json", **headers)
    r2 = server.post(url(tenant_a, f"checks/{check.id}/payments"), body, format="json", **headers)
    assert r1.status_code == 201, r1.content
    assert r1.json() == r2.json() and r2["Idempotent-Replayed"] == "true"
    assert r1.json()["tender"] == "house" and r1.json()["house_account_id"] == acct_id
    missing = server.post(
        url(tenant_a, f"checks/{check.id}/payments"),
        {"tender": "house", "amount": 1},
        format="json",
        **key(),
    )
    assert missing.status_code == 400

    headers = key()
    settle = {"amount": 473, "method": "check", "reference": "CHK 1001"}
    path = url(tenant_a, f"house-accounts/{acct_id}/payments")
    s1 = gm.post(path, settle, format="json", **headers)
    s2 = gm.post(path, settle, format="json", **headers)
    assert s1.status_code == 201, s1.content
    assert s1.json() == s2.json()
    assert s1.json()["amount"] == {"amount": -473, "currency": "USD"}
    assert server.post(path, settle, format="json", **key()).status_code == 403
    assert gm.post(path, settle, format="json").status_code == 400  # Idempotency-Key required

    statement = gm.get(url(tenant_a, f"house-accounts/{acct_id}/statement"))
    assert statement.status_code == 200
    body = statement.json()
    assert body["closing_balance"] == {"amount": 500, "currency": "USD"}
    assert [e["kind"] for e in body["entries"]] == ["charge", "payment"]
    assert body["entries"][0]["check_number"] == check.number
    assert server.get(url(tenant_a, f"house-accounts/{acct_id}/statement")).status_code == 403
    bad = gm.get(url(tenant_a, f"house-accounts/{acct_id}/statement"), {"start": "x"})
    assert bad.status_code == 400

    patched = gm.patch(
        url(tenant_a, f"house-accounts/{acct_id}"), {"credit_limit": 400}, format="json"
    )
    assert patched.status_code == 200
    assert patched.json()["available_credit"] == {"amount": 0, "currency": "USD"}
    assert (
        server.patch(url(tenant_a, f"house-accounts/{acct_id}"), {}, format="json").status_code
        == 403
    )


def test_pos04_house_api_other_org_account_is_404(tenant_a, tenant_b, client_for) -> None:
    foreign = account(tenant_b)
    gm = client_for(tenant_a.user("gm"))
    for path in (f"house-accounts/{foreign.id}/statement",):
        assert gm.get(url(tenant_a, path)).status_code == 404
    r = gm.patch(url(tenant_a, f"house-accounts/{foreign.id}"), {"name": "x"}, format="json")
    assert r.status_code == 404
    r = gm.post(
        url(tenant_a, f"house-accounts/{foreign.id}/payments"),
        {"amount": 1, "method": "cash"},
        format="json",
        **key(),
    )
    assert r.status_code == 404
    names = [a["name"] for a in gm.get(url(tenant_a, "house-accounts")).json()]
    assert names == []
