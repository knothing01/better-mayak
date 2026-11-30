"""Seller API tokens are encrypted at rest with Fernet (AES-128-CBC + HMAC). The key comes from SECRETS_KEY
and is never stored in the database. Tokens are never logged or returned by the API (only a 4-char hint)."""

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class SecretsKeyMissing(RuntimeError):
    pass


@lru_cache
def _fernet() -> Fernet:
    key = get_settings().secrets_key
    if not key:
        raise SecretsKeyMissing("SECRETS_KEY is not set; cannot store seller API tokens")
    return Fernet(key.encode())


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as e:
        raise ValueError("cannot decrypt token (wrong SECRETS_KEY?)") from e


def hint(token: str) -> str:
    return "…" + token[-4:] if len(token) >= 8 else "…"
