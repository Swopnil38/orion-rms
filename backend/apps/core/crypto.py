import base64
import hashlib
import hmac
import secrets
from typing import Any

from django.conf import settings

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I


def keyed_digest(value: str, *, purpose: str) -> str:
    """HMAC-SHA256 of ``value`` with the server secret, for lookup of low-entropy secrets."""
    key = f"{settings.SECRET_KEY}:{purpose}".encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_code(length: int = 8) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))


def _fernet() -> Any:
    from cryptography.fernet import Fernet

    key = settings.ORION_FIELD_ENCRYPTION_KEY
    if not key:  # local/test: derive a stable key from the secret key
        key = base64.urlsafe_b64encode(
            hashlib.sha256(f"{settings.SECRET_KEY}:fields".encode()).digest()
        )
    return Fernet(key)


def encrypt_bytes(data: bytes) -> bytes:
    """Encrypt documents before they reach object storage (CLAUDE.md §8)."""
    token: bytes = _fernet().encrypt(data)
    return token


def decrypt_bytes(token: bytes) -> bytes:
    data: bytes = _fernet().decrypt(token)
    return data
