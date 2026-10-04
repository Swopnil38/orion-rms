"""Feature flags for shipping safe slices of unfinished features (CLAUDE.md §12).

Flags come from the comma-separated ``ORION_FLAGS`` setting/env var. Per-org flags arrive when
a feature needs them.
"""

from django.conf import settings


def is_enabled(flag: str) -> bool:
    raw = getattr(settings, "ORION_FLAGS", "") or ""
    enabled = {f.strip() for f in raw.split(",") if f.strip()}
    return flag in enabled
