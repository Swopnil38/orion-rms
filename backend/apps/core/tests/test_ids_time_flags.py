from datetime import UTC, datetime, time

from django.test import override_settings

from apps.core.flags import is_enabled
from apps.core.ids import uuid7
from apps.core.time import business_day


def test_uuid7_is_version_7_and_time_sortable() -> None:
    ids = [uuid7() for _ in range(50)]
    assert all(i.version == 7 for i in ids)
    assert ids == sorted(ids)


class _Loc:
    timezone = "America/New_York"
    business_day_cutoff = time(4, 0)


def test_business_day_before_cutoff_belongs_to_previous_day() -> None:
    # 07:30 UTC = 03:30 New York (EDT) -> still Oct 3's business day
    assert str(business_day(_Loc(), datetime(2026, 10, 4, 7, 30, tzinfo=UTC))) == "2026-10-03"
    # 08:30 UTC = 04:30 New York -> Oct 4
    assert str(business_day(_Loc(), datetime(2026, 10, 4, 8, 30, tzinfo=UTC))) == "2026-10-04"


def test_business_day_requires_aware_datetime() -> None:
    import pytest

    with pytest.raises(ValueError):
        business_day(_Loc(), datetime(2026, 10, 4, 8, 30))


@override_settings(ORION_FLAGS="pos.split, kds.allday")
def test_flags() -> None:
    assert is_enabled("pos.split")
    assert is_enabled("kds.allday")
    assert not is_enabled("other")
