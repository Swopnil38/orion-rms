from __future__ import annotations

import uuid

from django.db.models import Model, QuerySet

from . import errors


def get_or_404[M: Model](qs: QuerySet[M], pk: uuid.UUID | str) -> M:
    """The object with ``pk`` in an already tenant-scoped queryset, or NotFound."""
    try:
        key = pk if isinstance(pk, uuid.UUID) else uuid.UUID(str(pk))
    except ValueError:
        raise errors.NotFound() from None
    obj = qs.filter(pk=key).first()
    if obj is None:
        raise errors.NotFound()
    return obj
