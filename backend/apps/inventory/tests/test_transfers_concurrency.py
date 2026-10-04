"""INV-07: two people sending (or receiving) the same transfer at once post it exactly once."""

from __future__ import annotations

import threading
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection

from apps.core import errors
from apps.inventory import services
from apps.inventory.models import StockMovement, Transfer

from .test_transfers import make_setup, on_hand

pytestmark = pytest.mark.django_db(transaction=True)


def _race(fn: Any, n: int = 2) -> list[str]:
    results: list[str] = []
    barrier = threading.Barrier(n)

    def run() -> None:
        try:
            barrier.wait()
            fn()
            results.append("ok")
        except errors.InvalidTransition:
            results.append("conflict")
        finally:
            connection.close()

    threads = [threading.Thread(target=run) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(results)


def test_inv07_concurrent_send_posts_once(tenant_a) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    transfer = services.create_transfer(
        from_location=s.commissary,
        to_location_id=s.main.id,
        lines=[{"ingredient_id": s.beef.id, "quantity": Decimal(1000)}],
    )
    assert _race(lambda: services.send_transfer(transfer=transfer)) == ["conflict", "ok"]
    assert StockMovement.objects.filter(source_id=str(transfer.id)).count() == 1
    assert on_hand(s.commissary, s.beef) == 9000


def test_inv07_concurrent_receive_posts_once(tenant_a) -> None:  # type: ignore[no-untyped-def]
    s = make_setup(tenant_a)
    transfer = services.create_transfer(
        from_location=s.commissary,
        to_location_id=s.main.id,
        lines=[{"ingredient_id": s.beef.id, "quantity": Decimal(1000)}],
    )
    services.send_transfer(transfer=transfer)
    [line] = Transfer.objects.get(pk=transfer.pk).lines.all()
    rows = [{"line_id": line.id, "received_quantity": Decimal(900)}]
    outcome = _race(lambda: services.receive_transfer(transfer=transfer, lines=rows))
    assert outcome == ["conflict", "ok"]
    assert on_hand(s.main, s.beef) == 900
