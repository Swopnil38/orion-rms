"""Signed, expiring tokens for public links (FOH-05 manage links, FOH-06 table QR codes).

A token is a tamper-proof claim, never a lookup key on its own: whoever resolves one must still
scope every query by the ids inside it. Tampered and wrong-purpose tokens look like an unknown
link (404); an expired one says so (404 ``link_expired``) so the guest page can offer a fresh
start.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from django.core import signing
from django.utils import timezone

from apps.core import errors

BOOKING_SALT = "orion.public.booking.v1"
TABLE_SALT = "orion.public.table.v1"
MAX_TOKEN_LENGTH = 512


def _issue(salt: str, claims: dict[str, Any], expires_at: datetime) -> str:
    return signing.dumps({**claims, "exp": int(expires_at.timestamp())}, salt=salt, compress=True)


def _read(salt: str, token: str) -> dict[str, Any]:
    if not token or len(token) > MAX_TOKEN_LENGTH:
        raise errors.NotFound()
    try:
        claims = signing.loads(token, salt=salt)
    except signing.BadSignature:
        raise errors.NotFound() from None
    if not isinstance(claims, dict) or not isinstance(claims.get("exp"), int):
        raise errors.NotFound()
    if claims["exp"] < int(timezone.now().timestamp()):
        raise errors.NotFound("This link has expired.", code="link_expired")
    return claims


def _uuid(value: Any) -> UUID:
    try:
        return UUID(str(value))
    except ValueError:
        raise errors.NotFound() from None


@dataclass(frozen=True)
class BookingClaim:
    location_id: UUID
    reservation_id: UUID


def issue_booking_token(*, location_id: UUID, reservation_id: UUID, expires_at: datetime) -> str:
    return _issue(BOOKING_SALT, {"l": str(location_id), "r": str(reservation_id)}, expires_at)


def read_booking_token(token: str) -> BookingClaim:
    claims = _read(BOOKING_SALT, token)
    return BookingClaim(location_id=_uuid(claims.get("l")), reservation_id=_uuid(claims.get("r")))


@dataclass(frozen=True)
class TableClaim:
    location_id: UUID
    table_id: UUID
    version: int


def issue_table_token(
    *, location_id: UUID, table_id: UUID, version: int, expires_at: datetime
) -> str:
    return _issue(TABLE_SALT, {"l": str(location_id), "t": str(table_id), "v": version}, expires_at)


def read_table_token(token: str) -> TableClaim:
    claims = _read(TABLE_SALT, token)
    version = claims.get("v")
    if not isinstance(version, int):
        raise errors.NotFound()
    return TableClaim(
        location_id=_uuid(claims.get("l")), table_id=_uuid(claims.get("t")), version=version
    )
