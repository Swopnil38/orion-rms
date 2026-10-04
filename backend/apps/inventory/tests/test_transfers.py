"""INV-07: transfers between locations of one organization (or from a commissary)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from apps.accounts import services as accounts_services
from apps.audit.models import AuditEntry
from apps.inventory import selectors, services
from apps.inventory.models import IngredientStock, MovementKind, StockMovement, Transfer
from apps.tenancy import services as tenancy_services
from conftest import PASSWORD

pytestmark = pytest.mark.django_db


@dataclass
class Setup:
    main: Any
    commissary: Any
    beef: Any
    onion: Any
    commissary_chef: Any


def make_setup(tenant: Any) -> Setup:
    """A commissary next to the tenant's main location, stocked with beef and onions."""
    commissary = tenancy_services.create_location(
        brand=tenant.location.brand, name="Central Kitchen", is_commissary=True
    )
    beef = services.save_ingredient(
        organization=tenant.org, data={"name": "Ground beef", "base_unit": "g"}
    )
    onion = services.save_ingredient(
        organization=tenant.org, data={"name": "Onion", "base_unit": "g"}
    )
    services.receive(
        location=commissary,
        lines=[
            {"ingredient_id": beef.id, "quantity": Decimal(10_000), "unit_price": 2},
            {"ingredient_id": onion.id, "quantity": Decimal(5_000), "unit_price": 1},
        ],
    )
    chef = accounts_services.create_user(
        email=f"cchef@{tenant.org.slug}.test", full_name="Central Chef", password=PASSWORD
    )
    accounts_services.grant_role(
        user=chef, organization=tenant.org, role="chef", location=commissary
    )
    return Setup(tenant.location, commissary, beef, onion, chef)


def url(location: Any, path: str) -> str:
    return f"/api/v1/locations/{location.id}/inventory/{path}"


def key() -> dict[str, str]:
    return {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}


def on_hand(location: Any, ingredient: Any) -> Decimal:
    stock = IngredientStock.objects.filter(location=location, ingredient=ingredient).first()
    return stock.on_hand if stock else Decimal(0)


def create(client: Any, s: Setup, beef: str = "4000", onion: str = "1000") -> Any:
    return client.post(
        url(s.commissary, "transfers"),
        {
            "to_location_id": str(s.main.id),
            "notes": "Tuesday run",
            "lines": [
                {"ingredient_id": str(s.beef.id), "quantity": beef},
                {"ingredient_id": str(s.onion.id), "quantity": onion},
            ],
        },
        format="json",
        **key(),
    )


def receive_body(transfer: dict[str, Any], received: dict[str, str]) -> dict[str, Any]:
    return {
        "notes": "one bag split",
        "lines": [
            {"line_id": ln["id"], "received_quantity": received[ln["ingredient_name"]]}
            for ln in transfer["lines"]
        ],
    }


def test_inv07_full_flow_moves_stock_at_sender_cost(  # type: ignore[no-untyped-def]
    tenant_a, client_for, django_capture_on_commit_callbacks
) -> None:
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    created = create(sender, s)
    assert created.status_code == 201, created.content
    t = created.json()
    assert t["status"] == "draft"
    assert t["number"] == 1
    assert t["from_location"]["is_commissary"] is True
    # Drafts change nothing and are not visible to the receiver yet.
    assert on_hand(s.commissary, s.beef) == 10_000
    receiver = client_for(tenant_a.user("chef"))
    assert receiver.get(url(s.main, "transfers/incoming")).json() == []

    sent = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key())
    assert sent.status_code == 200, sent.content
    body = sent.json()
    assert body["status"] == "sent"
    beef_line = next(ln for ln in body["lines"] if ln["ingredient_name"] == "Ground beef")
    assert Decimal(beef_line["unit_cost"]) == 2
    assert beef_line["value"] == {"amount": 8000, "currency": "USD"}
    assert on_hand(s.commissary, s.beef) == 6_000
    out = StockMovement.objects.get(
        location=s.commissary, ingredient=s.beef, kind=MovementKind.TRANSFER_OUT
    )
    assert out.quantity == -4000
    assert out.unit_cost == 2

    [incoming] = receiver.get(url(s.main, "transfers/incoming")).json()
    assert incoming["id"] == t["id"]
    with django_capture_on_commit_callbacks(execute=True):
        got = receiver.post(
            url(s.main, f"transfers/{t['id']}/receive"),
            receive_body(body, {"Ground beef": "4000", "Onion": "1000"}),
            format="json",
            **key(),
        )
    assert got.status_code == 200, got.content
    assert got.json()["status"] == "received"
    assert on_hand(s.main, s.beef) == 4000
    stock = IngredientStock.objects.get(location=s.main, ingredient=s.beef)
    assert stock.avg_unit_cost == 2  # cost carried from the sender
    assert all(Decimal(ln["variance"]) == 0 for ln in got.json()["lines"])
    actions = set(AuditEntry.objects.filter(object_id=t["id"]).values_list("action", flat=True))
    assert actions == {"inventory.transfer_sent", "inventory.transfer_received"}


def test_inv07_partial_receipt_records_variance(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    t = create(sender, s).json()
    body = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key()).json()
    got = client_for(tenant_a.user("chef")).post(
        url(s.main, f"transfers/{t['id']}/receive"),
        receive_body(body, {"Ground beef": "3500", "Onion": "0"}),
        format="json",
        **key(),
    )
    assert got.status_code == 200, got.content
    lines = {ln["ingredient_name"]: ln for ln in got.json()["lines"]}
    assert Decimal(lines["Ground beef"]["variance"]) == -500
    assert lines["Ground beef"]["variance_value"]["amount"] == -1000
    assert Decimal(lines["Onion"]["variance"]) == -1000
    assert got.json()["receive_notes"] == "one bag split"
    # Only what arrived lands at the receiver; the sender stays debited for all of it.
    assert on_hand(s.main, s.beef) == 3500
    assert on_hand(s.main, s.onion) == 0
    assert on_hand(s.commissary, s.beef) == 6000
    entry = AuditEntry.objects.get(action="inventory.transfer_received", object_id=t["id"])
    assert entry.after["variance_value"] == -2000  # 500 g x 2 + 1000 g x 1
    assert entry.after["variance_lines"] == 2


def test_inv07_receipt_must_cover_every_line(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    t = create(sender, s).json()
    body = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key()).json()
    partial = {"lines": [{"line_id": body["lines"][0]["id"], "received_quantity": "1"}]}
    r = client_for(tenant_a.user("chef")).post(
        url(s.main, f"transfers/{t['id']}/receive"), partial, format="json", **key()
    )
    assert r.status_code == 400
    negative = receive_body(body, {"Ground beef": "-1", "Onion": "1"})
    r = client_for(tenant_a.user("chef")).post(
        url(s.main, f"transfers/{t['id']}/receive"), negative, format="json", **key()
    )
    assert r.status_code == 400
    assert Transfer.objects.get(pk=t["id"]).status == "sent"


def test_inv07_state_machine(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    receiver = client_for(tenant_a.user("chef"))
    t = create(sender, s).json()
    tid = t["id"]
    # A draft cannot be received (the receiver cannot even see it).
    assert (
        receiver.post(
            url(s.main, f"transfers/{tid}/receive"), {"lines": []}, format="json", **key()
        ).status_code
        == 404
    )
    # Drafts can be edited.
    edited = sender.patch(
        url(s.commissary, f"transfers/{tid}"),
        {"lines": [{"ingredient_id": str(s.beef.id), "quantity": "100"}]},
        format="json",
    )
    assert edited.status_code == 200
    assert len(edited.json()["lines"]) == 1
    body = sender.post(url(s.commissary, f"transfers/{tid}/send"), **key()).json()
    # Sent: no more edits or sends.
    assert (
        sender.patch(
            url(s.commissary, f"transfers/{tid}"), {"notes": "x"}, format="json"
        ).status_code
        == 409
    )
    again = sender.post(url(s.commissary, f"transfers/{tid}/send"), **key())
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "invalid_transition"
    receiver.post(
        url(s.main, f"transfers/{tid}/receive"),
        receive_body(body, {"Ground beef": "100"}),
        format="json",
        **key(),
    )
    # Received: final.
    assert sender.post(url(s.commissary, f"transfers/{tid}/cancel"), **key()).status_code == 409
    assert (
        receiver.post(
            url(s.main, f"transfers/{tid}/receive"),
            receive_body(body, {"Ground beef": "100"}),
            format="json",
            **key(),
        ).status_code
        == 409
    )
    assert on_hand(s.main, s.beef) == 100


def test_inv07_cancel_draft_and_cancel_in_transit(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    draft = create(sender, s).json()
    r = sender.post(url(s.commissary, f"transfers/{draft['id']}/cancel"), **key())
    assert r.json()["status"] == "cancelled"
    assert not StockMovement.objects.filter(source_id=draft["id"]).exists()

    t = create(sender, s).json()
    assert t["number"] == 2
    sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key())
    assert on_hand(s.commissary, s.beef) == 6000
    r = sender.post(url(s.commissary, f"transfers/{t['id']}/cancel"), **key())
    assert r.status_code == 200
    assert on_hand(s.commissary, s.beef) == 10_000  # back where it was
    assert IngredientStock.objects.get(location=s.commissary, ingredient=s.beef).avg_unit_cost == 2
    assert AuditEntry.objects.filter(
        action="inventory.transfer_cancelled", object_id=t["id"]
    ).exists()


def test_inv07_cannot_send_more_than_on_hand(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    t = create(sender, s, beef="20000").json()
    r = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key())
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "insufficient_stock"
    assert on_hand(s.commissary, s.onion) == 5000  # nothing half-posted


def test_inv07_validation(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    client = client_for(s.commissary_chef)
    to_self = {
        "to_location_id": str(s.commissary.id),
        "lines": [{"ingredient_id": str(s.beef.id), "quantity": "1"}],
    }
    assert (
        client.post(url(s.commissary, "transfers"), to_self, format="json", **key()).status_code
        == 400
    )
    zero = {
        "to_location_id": str(s.main.id),
        "lines": [{"ingredient_id": str(s.beef.id), "quantity": "0"}],
    }
    assert (
        client.post(url(s.commissary, "transfers"), zero, format="json", **key()).status_code == 400
    )
    dup = {
        "to_location_id": str(s.main.id),
        "lines": [{"ingredient_id": str(s.beef.id), "quantity": "1"}] * 2,
    }
    assert (
        client.post(url(s.commissary, "transfers"), dup, format="json", **key()).status_code == 400
    )


def test_inv07_cross_organization_transfer_is_impossible(tenant_a, tenant_b, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    owner = client_for(tenant_a.user("owner"))
    body = {
        "to_location_id": str(tenant_b.location.id),
        "lines": [{"ingredient_id": str(s.beef.id), "quantity": "1"}],
    }
    r = owner.post(url(s.commissary, "transfers"), body, format="json", **key())
    assert r.status_code == 400
    assert "to_location_id" in r.json()["error"]["fields"]
    # Nor with another org's ingredient.
    foreign = services.save_ingredient(
        organization=tenant_b.org, data={"name": "Bravo beef", "base_unit": "g"}
    )
    body = {
        "to_location_id": str(s.main.id),
        "lines": [{"ingredient_id": str(foreign.id), "quantity": "1"}],
    }
    assert (
        owner.post(url(s.commissary, "transfers"), body, format="json", **key()).status_code == 404
    )
    # The service refuses too, whatever the caller.
    with pytest.raises(Exception):  # noqa: B017
        services.create_transfer(
            from_location=s.commissary,
            to_location_id=tenant_b.location.id,
            lines=[{"ingredient_id": s.beef.id, "quantity": Decimal(1)}],
        )
    # Another org's owner cannot see or act on the transfer from their own location either.
    t = create(client_for(s.commissary_chef), s).json()
    other = client_for(tenant_b.user("owner"))
    assert other.get(url(tenant_b.location, f"transfers/{t['id']}")).status_code == 404
    assert (
        other.post(url(tenant_b.location, f"transfers/{t['id']}/send"), **key()).status_code == 404
    )
    assert other.get(url(s.commissary, f"transfers/{t['id']}")).status_code == 404
    assert Transfer.objects.filter(organization=tenant_b.org).count() == 0


def test_inv07_permission_at_each_side(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    t = create(sender, s).json()
    main_chef = client_for(tenant_a.user("chef"))
    # The main location's chef has no role at the commissary: cannot send its transfer.
    assert (
        main_chef.post(url(s.commissary, f"transfers/{t['id']}/send"), **key()).status_code == 404
    )
    # ...nor send it from their own location URL (they are not the sender).
    assert main_chef.post(url(s.main, f"transfers/{t['id']}/send"), **key()).status_code == 404
    body = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **key()).json()
    recv = receive_body(body, {"Ground beef": "4000", "Onion": "1000"})
    # The sender cannot receive their own transfer (no role at the destination, and not the
    # receiving side at their own location).
    assert (
        sender.post(
            url(s.main, f"transfers/{t['id']}/receive"), recv, format="json", **key()
        ).status_code
        == 404
    )
    assert (
        sender.post(
            url(s.commissary, f"transfers/{t['id']}/receive"), recv, format="json", **key()
        ).status_code
        == 404
    )
    # A cook at the destination can see it but lacks inventory.transfer.
    cook = client_for(tenant_a.user("cook"))
    assert cook.get(url(s.main, f"transfers/{t['id']}")).status_code == 200
    denied = cook.post(url(s.main, f"transfers/{t['id']}/receive"), recv, format="json", **key())
    assert denied.status_code == 403
    assert (
        client_for(tenant_a.user("server")).get(url(s.main, "transfers/incoming")).status_code
        == 403
    )
    # The shift manager at the destination may receive.
    ok = client_for(tenant_a.user("shift_manager")).post(
        url(s.main, f"transfers/{t['id']}/receive"), recv, format="json", **key()
    )
    assert ok.status_code == 200


def test_inv07_replayed_send_and_receive_are_idempotent(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    sender = client_for(s.commissary_chef)
    t = create(sender, s).json()
    send_key = key()
    first = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **send_key)
    replay = sender.post(url(s.commissary, f"transfers/{t['id']}/send"), **send_key)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert StockMovement.objects.filter(source_id=t["id"], kind="transfer_out").count() == 2
    assert on_hand(s.commissary, s.beef) == 6000

    receiver = client_for(tenant_a.user("chef"))
    recv_key = key()
    body = receive_body(first.json(), {"Ground beef": "4000", "Onion": "1000"})
    a = receiver.post(url(s.main, f"transfers/{t['id']}/receive"), body, format="json", **recv_key)
    b = receiver.post(url(s.main, f"transfers/{t['id']}/receive"), body, format="json", **recv_key)
    assert a.status_code == b.status_code == 200
    assert StockMovement.objects.filter(source_id=t["id"], kind="transfer_in").count() == 2
    assert on_hand(s.main, s.beef) == 4000


def test_inv07_writes_require_idempotency_key(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    t = create(client_for(s.commissary_chef), s).json()
    r = client_for(s.commissary_chef).post(url(s.commissary, f"transfers/{t['id']}/send"))
    assert r.status_code == 400


def test_inv07_lists_and_destinations(tenant_a, client_for) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    owner = client_for(tenant_a.user("owner"))
    t = create(owner, s).json()
    out = owner.get(url(s.commissary, "transfers/outgoing")).json()
    assert [row["id"] for row in out] == [t["id"]]
    assert owner.get(url(s.commissary, "transfers/outgoing?status=sent")).json() == []
    assert owner.get(url(s.commissary, "transfers/incoming")).json() == []
    dests = owner.get(url(s.commissary, "transfer-destinations")).json()
    assert [d["id"] for d in dests] == [str(s.main.id)]
    to_commissary = owner.get(url(s.main, "transfer-destinations")).json()
    assert to_commissary == [
        {"id": str(s.commissary.id), "name": "Central Kitchen", "is_commissary": True}
    ]


def test_inv07_list_query_count_is_flat(
    tenant_a, client_for, django_assert_max_num_queries
) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    client = client_for(s.commissary_chef)
    for _ in range(3):
        create(client, s)
    with django_assert_max_num_queries(12):
        assert len(client.get(url(s.commissary, "transfers/outgoing")).json()) == 3


def test_inv07_selector_scopes_by_location(tenant_a) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    t = services.create_transfer(
        from_location=s.commissary,
        to_location_id=s.main.id,
        lines=[{"ingredient_id": s.beef.id, "quantity": Decimal(5)}],
    )
    assert selectors.get_transfer(s.commissary, t.id, side="from") == t
    from apps.core import errors

    with pytest.raises(errors.NotFound):
        selectors.get_transfer(s.main, t.id)  # draft: invisible to the receiver
