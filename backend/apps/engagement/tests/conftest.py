"""Import the URL conf (and with it DRF's throttling) before any test freezes time.

freezegun swaps ``time.time`` in modules imported while a clock is frozen, and Django loads the
URL conf lazily on the first request, so a first request made inside ``freeze_time`` would leave
DRF's throttle with a fake timer for every later test."""

from django.urls import get_resolver

get_resolver().url_patterns  # noqa: B018
