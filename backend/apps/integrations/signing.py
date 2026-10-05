"""Signed partner requests (INT-07, INT-09): HMAC-SHA256 over timestamp, nonce, method, path, body.

Header ``X-Orion-Signature: t=<unix seconds>,n=<nonce>,v1=<hex digest>``. The secret is per
location connection. A request is rejected when the digest differs (constant-time compare) or the
timestamp is outside the tolerance; the caller additionally rejects a nonce it has already seen
(replay). Used by the fake adapters and the Google Reserve gateway; the Uber Eats and DoorDash
live adapters verify their providers' native signature headers instead.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass

TOLERANCE_SECONDS = 300
HEADER = "X-Orion-Signature"


class SignatureError(ValueError):
    pass


@dataclass(frozen=True)
class VerifiedRequest:
    timestamp: int
    nonce: str


def _digest(secret: str, *, timestamp: int, nonce: str, method: str, path: str, body: bytes) -> str:
    message = b".".join(
        [str(timestamp).encode(), nonce.encode(), method.upper().encode(), path.encode(), body]
    )
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def sign(
    secret: str,
    *,
    method: str,
    path: str,
    body: bytes = b"",
    nonce: str,
    timestamp: int | None = None,
) -> str:
    """The header value for a request (used by tests and by the fake partner)."""
    ts = int(time.time()) if timestamp is None else timestamp
    digest = _digest(secret, timestamp=ts, nonce=nonce, method=method, path=path, body=body)
    return f"t={ts},n={nonce},v1={digest}"


def verify(
    secret: str, *, header: str, method: str, path: str, body: bytes, now: float | None = None
) -> VerifiedRequest:
    """Raise ``SignatureError`` unless the header is a fresh, correct signature."""
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        timestamp = int(parts["t"])
        nonce = parts["n"]
        given = parts["v1"]
    except (KeyError, ValueError):
        raise SignatureError("malformed signature") from None
    if not secret or not nonce or len(nonce) > 128:
        raise SignatureError("invalid signature")
    expected = _digest(
        secret, timestamp=timestamp, nonce=nonce, method=method, path=path, body=body
    )
    if not hmac.compare_digest(expected, given):
        raise SignatureError("invalid signature")
    current = time.time() if now is None else now
    if abs(current - timestamp) > TOLERANCE_SECONDS:
        raise SignatureError("stale signature")
    return VerifiedRequest(timestamp=timestamp, nonce=nonce)
