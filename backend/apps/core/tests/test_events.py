from dataclasses import dataclass

import pytest
from django.db import transaction

from apps.core.events import DomainEvent, publish, subscribe, unsubscribe


@dataclass(frozen=True, kw_only=True)
class Pinged(DomainEvent):
    value: int


@pytest.mark.django_db(transaction=True)
def test_handlers_run_after_commit_only() -> None:
    seen: list[int] = []

    def handler(event: Pinged) -> None:
        seen.append(event.value)

    subscribe(Pinged)(handler)
    try:
        with transaction.atomic():
            publish(Pinged(value=1))
            assert seen == []
        assert seen == [1]

        with pytest.raises(RuntimeError), transaction.atomic():
            publish(Pinged(value=2))
            raise RuntimeError("rollback")
        assert seen == [1]
    finally:
        unsubscribe(Pinged, handler)


@pytest.mark.django_db(transaction=True)
def test_failing_handler_does_not_break_others() -> None:
    seen: list[int] = []

    def bad(event: Pinged) -> None:
        raise ValueError("boom")

    def good(event: Pinged) -> None:
        seen.append(event.value)

    subscribe(Pinged)(bad)
    subscribe(Pinged)(good)
    try:
        publish(Pinged(value=3))
        assert seen == [3]
    finally:
        unsubscribe(Pinged, bad)
        unsubscribe(Pinged, good)
