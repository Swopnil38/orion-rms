"""GST-03 Loyalty: earn on closed checks, tiers, redemption as a check discount, ledger."""

from __future__ import annotations

import pytest

from apps.accounts import permissions as perms
from apps.audit.models import AuditEntry
from apps.core import errors
from apps.engagement import selectors, services
from apps.engagement.models import PointsEntry, Redemption
from apps.menu.tests.factories import make_menu
from apps.orders import selectors as orders_selectors
from apps.orders import services as orders
from apps.orders.tests.factories import approval
from apps.payments.tests.factories import ready_check

from .factories import closed_check_for, make_guest

pytestmark = pytest.mark.django_db


@pytest.fixture
def menu(tenant_a):
    return make_menu(tenant_a)


def account(tenant, guest):
    return selectors.account_for(tenant.org, guest.id)


def fund(tenant, guest, points):
    services.adjust_points(
        organization=tenant.org,
        guest_id=guest.id,
        points=points,
        reason="Starting balance",
        actor=tenant.user("gm"),
    )


def make_reward(tenant, **kw):
    data = {"name": "$5 off", "points_cost": 100, "discount_amount": 500, **kw}
    return services.save_reward(organization=tenant.org, data=data)


def open_guest_check(tenant, menu, guest):
    return ready_check(tenant, menu, guest_id=guest.id, sent=False)


# --- Earning ------------------------------------------------------------------------------------


def test_gst03_points_earned_on_closed_check_via_event(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a)
    closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    acct = account(tenant_a, guest)
    # 895 net of tax, 1 point per 1.00 spent, Bronze (1.0x): 8 points
    assert (acct.balance, acct.lifetime_points, acct.tier) == (8, 8, "Bronze")
    entry = PointsEntry.objects.get(account=acct)
    assert (entry.kind, entry.points, entry.balance_after) == ("earn", 8, 8)


def test_gst03_earn_is_idempotent_on_replay(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a)
    check = closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    for _ in range(3):
        assert services.sync_check_earn(organization_id=tenant_a.org.id, check_id=check.id) == 0
    assert PointsEntry.objects.filter(account=account(tenant_a, guest)).count() == 1


def test_gst03_no_points_without_guest_on_check(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    from apps.engagement.models import LoyaltyAccount

    from .factories import pay_and_close

    check = ready_check(tenant_a, menu)
    with django_capture_on_commit_callbacks(execute=True):
        pay_and_close(tenant_a, check)
    assert not LoyaltyAccount.objects.exists()


def test_gst03_points_per_unit_and_tier_multiplier(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    services.update_settings(
        organization=tenant_a.org, data={"points_per_unit": 10}, actor=tenant_a.user("gm")
    )
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 500)  # lifetime 500 reaches Silver (1.1x)
    assert account(tenant_a, guest).tier == "Silver"
    closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    # 895 * 10 / 100 = 89 base, x1.1 = 97 (rounded down)
    assert account(tenant_a, guest).balance == 500 + 97


def test_gst03_tier_thresholds_follow_lifetime_points_not_balance(tenant_a) -> None:
    guest = make_guest(tenant_a)
    make_reward(tenant_a, points_cost=400)
    fund(tenant_a, guest, 1_500)
    assert account(tenant_a, guest).tier == "Gold"
    fund(tenant_a, guest, 3_500)
    assert account(tenant_a, guest).tier == "Obsidian"
    # spending points never costs the tier
    services.adjust_points(
        organization=tenant_a.org,
        guest_id=guest.id,
        points=-4_000,
        reason="x",
        actor=tenant_a.user("gm"),
    )
    acct = account(tenant_a, guest)
    assert acct.balance == 1_000 and acct.tier == "Silver"  # adjustments do move lifetime


def test_gst03_reopen_gives_points_back_and_reclose_earns_once(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a)
    check = closed_check_for(tenant_a, menu, guest, django_capture_on_commit_callbacks)
    with django_capture_on_commit_callbacks(execute=True):
        orders.reopen_check(check=check, actor=tenant_a.user("shift_manager"), reason="Wrong tip")
    assert account(tenant_a, guest).balance == 0
    with django_capture_on_commit_callbacks(execute=True):
        orders.close_check(
            check=orders_selectors.get_check(tenant_a.location, check.id),
            actor=tenant_a.user("server"),
        )
    acct = account(tenant_a, guest)
    assert acct.balance == 8
    kinds = list(PointsEntry.objects.filter(account=acct).values_list("kind", flat=True))
    assert sorted(kinds) == ["earn", "earn", "earn_reversal"]


def test_gst03_ledger_is_append_only_and_balance_matches_sum(tenant_a) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 120)
    services.adjust_points(
        organization=tenant_a.org,
        guest_id=guest.id,
        points=-20,
        reason="Fix",
        actor=tenant_a.user("gm"),
    )
    acct = account(tenant_a, guest)
    assert acct.balance == selectors.ledger_sum(acct) == 100
    entry = PointsEntry.objects.filter(account=acct).first()
    entry.points = 1
    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        entry.delete()


def test_gst03_adjustment_needs_reason_and_cannot_go_negative(tenant_a) -> None:
    guest = make_guest(tenant_a)
    with pytest.raises(errors.ValidationError):
        services.adjust_points(
            organization=tenant_a.org,
            guest_id=guest.id,
            points=10,
            reason=" ",
            actor=tenant_a.user("gm"),
        )
    with pytest.raises(errors.BusinessRuleViolation):
        services.adjust_points(
            organization=tenant_a.org,
            guest_id=guest.id,
            points=-1,
            reason="x",
            actor=tenant_a.user("gm"),
        )


# --- Redemption ---------------------------------------------------------------------------------


def test_gst03_redeem_applies_discount_through_orders_and_debits_points(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 150)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    assert check.total == 973
    redemption = services.redeem(
        location=tenant_a.location,
        check_id=check.id,
        reward_id=reward.id,
        actor=tenant_a.user("server"),
    )
    check = orders_selectors.get_check(tenant_a.location, check.id)
    assert int(check.discount_total) == 500
    assert check.total < 973  # re-priced by the orders service, tax included
    assert (redemption.points, int(redemption.discount_amount)) == (100, 500)
    assert account(tenant_a, guest).balance == 50
    applied = check.discounts.get()
    assert applied.name == "Reward: $5 off" and applied.kind == "amount"
    assert AuditEntry.objects.filter(action="loyalty.redeemed").exists()


def test_gst03_redeem_rejects_insufficient_points_and_changes_nothing(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 99)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.redeem(
            location=tenant_a.location,
            check_id=check.id,
            reward_id=reward.id,
            actor=tenant_a.user("server"),
        )
    assert exc.value.code == "insufficient_points"
    assert account(tenant_a, guest).balance == 99
    assert not Redemption.objects.exists()
    assert int(orders_selectors.get_check(tenant_a.location, check.id).discount_total) == 0


def test_gst03_cannot_redeem_twice_beyond_balance(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 150)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    kw = {
        "location": tenant_a.location,
        "check_id": check.id,
        "reward_id": reward.id,
        "actor": tenant_a.user("server"),
    }
    services.redeem(**kw)
    with pytest.raises(errors.BusinessRuleViolation):
        services.redeem(**kw)
    assert Redemption.objects.count() == 1


def test_gst03_discount_is_capped_at_what_is_left_on_the_check(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 5_000)
    reward = make_reward(tenant_a, points_cost=100, discount_amount=5_000)
    check = open_guest_check(tenant_a, menu, guest)  # subtotal 895
    redemption = services.redeem(
        location=tenant_a.location,
        check_id=check.id,
        reward_id=reward.id,
        actor=tenant_a.user("server"),
    )
    assert int(redemption.discount_amount) == 895
    check = orders_selectors.get_check(tenant_a.location, check.id)
    assert check.total == 0
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.redeem(
            location=tenant_a.location,
            check_id=check.id,
            reward_id=reward.id,
            actor=tenant_a.user("server"),
        )
    assert exc.value.code == "nothing_to_discount"


def test_gst03_reward_needing_approval_requires_manager_or_token(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 1_000)
    reward = make_reward(tenant_a, requires_approval=True)
    check = open_guest_check(tenant_a, menu, guest)
    kw = {"location": tenant_a.location, "check_id": check.id, "reward_id": reward.id}
    with pytest.raises(errors.PermissionDenied) as exc:
        services.redeem(actor=tenant_a.user("server"), **kw)
    assert exc.value.code == "approval_required"
    token = approval(tenant_a, perms.LOYALTY_REDEEM_APPROVE)
    redemption = services.redeem(actor=tenant_a.user("server"), approval_token=token, **kw)
    assert redemption.approved_by_id == tenant_a.user("shift_manager").pk
    # the token was consumed: reusing it fails
    reward2 = make_reward(tenant_a, name="Dessert", points_cost=10, requires_approval=True)
    with pytest.raises(errors.PermissionDenied):
        services.redeem(
            location=tenant_a.location,
            check_id=check.id,
            reward_id=reward2.id,
            actor=tenant_a.user("server"),
            approval_token=token,
        )
    # a manager needs no token
    services.redeem(
        location=tenant_a.location,
        check_id=check.id,
        reward_id=reward2.id,
        actor=tenant_a.user("shift_manager"),
    )


def test_gst03_redeem_needs_guest_open_check_and_active_reward(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 500)
    reward = make_reward(tenant_a)
    anonymous = ready_check(tenant_a, menu, sent=False)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.redeem(
            location=tenant_a.location,
            check_id=anonymous.id,
            reward_id=reward.id,
            actor=tenant_a.user("server"),
        )
    assert exc.value.code == "no_guest_on_check"
    check = open_guest_check(tenant_a, menu, guest)
    services.save_reward(organization=tenant_a.org, data={"is_active": False}, reward=reward)
    with pytest.raises(errors.BusinessRuleViolation) as exc:
        services.redeem(
            location=tenant_a.location,
            check_id=check.id,
            reward_id=reward.id,
            actor=tenant_a.user("server"),
        )
    assert exc.value.code == "reward_inactive"


def test_gst03_reverse_redemption_removes_discount_and_refunds_points(tenant_a, menu) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 150)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    r = services.redeem(
        location=tenant_a.location,
        check_id=check.id,
        reward_id=reward.id,
        actor=tenant_a.user("server"),
    )
    services.reverse_redemption(
        location=tenant_a.location, redemption_id=r.id, actor=tenant_a.user("server")
    )
    services.reverse_redemption(  # replay is harmless
        location=tenant_a.location, redemption_id=r.id, actor=tenant_a.user("server")
    )
    assert account(tenant_a, guest).balance == 150
    assert orders_selectors.get_check(tenant_a.location, check.id).total == 973


def test_gst03_voiding_the_check_returns_redeemed_points(
    tenant_a, menu, django_capture_on_commit_callbacks
) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 150)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    services.redeem(
        location=tenant_a.location,
        check_id=check.id,
        reward_id=reward.id,
        actor=tenant_a.user("server"),
    )
    with django_capture_on_commit_callbacks(execute=True):
        orders.void_check(check=check, actor=tenant_a.user("server"), reason="")
    assert account(tenant_a, guest).balance == 150
    assert not selectors.active_redemptions_for_check(tenant_a.org, check.id).exists()


# --- API ----------------------------------------------------------------------------------------


def url(tenant, path):
    return f"/api/v1/locations/{tenant.location.id}/{path}"


def test_gst03_api_redeem_is_idempotent_and_permissioned(tenant_a, menu, client_for) -> None:
    guest = make_guest(tenant_a)
    fund(tenant_a, guest, 300)
    reward = make_reward(tenant_a)
    check = open_guest_check(tenant_a, menu, guest)
    body = {"check_id": str(check.id), "reward_id": str(reward.id)}
    server = client_for(tenant_a.user("server"))
    headers = {"HTTP_IDEMPOTENCY_KEY": "redeem-1"}
    first = server.post(url(tenant_a, "loyalty/redemptions"), body, format="json", **headers)
    assert first.status_code == 201, first.content
    assert first.json()["discount_amount"] == {"amount": 500, "currency": "USD"}
    second = server.post(url(tenant_a, "loyalty/redemptions"), body, format="json", **headers)
    assert second.status_code == 201 and second.json()["id"] == first.json()["id"]
    assert Redemption.objects.count() == 1
    assert account(tenant_a, guest).balance == 200
    # a host can look a guest up but not redeem; a cook can do neither
    host = client_for(tenant_a.user("host"))
    assert host.get(url(tenant_a, f"guests/{guest.id}/loyalty")).status_code == 200
    assert (
        host.post(
            url(tenant_a, "loyalty/redemptions"), body, format="json", HTTP_IDEMPOTENCY_KEY="h"
        ).status_code
        == 403
    )
    assert (
        client_for(tenant_a.user("cook"))
        .get(url(tenant_a, f"guests/{guest.id}/loyalty"))
        .status_code
        == 403
    )
    # delete reverses
    gone = server.delete(url(tenant_a, f"loyalty/redemptions/{first.json()['id']}"))
    assert gone.status_code == 204
    assert account(tenant_a, guest).balance == 300


def test_gst03_api_catalog_is_gm_only_and_other_tenant_cannot_reach_guest(
    tenant_a, tenant_b, client_for
) -> None:
    guest = make_guest(tenant_a)
    gm = client_for(tenant_a.user("gm"))
    created = gm.post(
        url(tenant_a, "loyalty/rewards"),
        {"name": "Free dessert", "points_cost": 200, "discount_amount": 900},
        format="json",
    )
    assert created.status_code == 201
    assert created.json()["discount_amount"]["amount"] == 900
    server = client_for(tenant_a.user("server"))
    assert server.post(url(tenant_a, "loyalty/rewards"), {}, format="json").status_code == 403
    assert [r["name"] for r in server.get(url(tenant_a, "loyalty/rewards")).json()] == [
        "Free dessert"
    ]
    tiers = gm.get(url(tenant_a, "loyalty/tiers")).json()
    assert [t["name"] for t in tiers] == ["Bronze", "Silver", "Gold", "Obsidian"]
    # another organization's owner gets 404 for this guest, via their own location
    other = client_for(tenant_b.user("owner"))
    assert other.get(url(tenant_b, f"guests/{guest.id}/loyalty")).status_code == 404
    assert other.get(url(tenant_b, f"guests/{guest.id}/dna")).status_code == 404
