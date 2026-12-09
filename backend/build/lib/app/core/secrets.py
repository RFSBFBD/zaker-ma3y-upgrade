"""Encryption of API keys at rest. The master secret lives only in the server environment (MSP_SECRET_KEY), never in the
database or the repo. Without it nothing can be stored or read: callers get SecretsUnavailable, never a plaintext fallback."""
from __future__ import annotations
import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken


class SecretsUnavailable(Exception):
    pass


def _fernet() -> Fernet:
    raw = os.environ.get("MSP_SECRET_KEY", "")
    if len(raw) < 16:
        raise SecretsUnavailable("MSP_SECRET_KEY is not set (min 16 chars)")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as e:
        raise SecretsUnavailable("stored key cannot be decrypted with the current MSP_SECRET_KEY") from e


def mask(plain: str) -> str:
    """What the admin may see after saving: the last 4 characters only."""
    return "••••" + plain[-4:] if len(plain) >= 8 else "••••"
