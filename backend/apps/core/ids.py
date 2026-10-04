"""Primary key generation. UUIDv7 is time-sortable and safe to generate on clients (offline POS)."""

import uuid

import uuid6


def uuid7() -> uuid.UUID:
    return uuid.UUID(bytes=uuid6.uuid7().bytes)
