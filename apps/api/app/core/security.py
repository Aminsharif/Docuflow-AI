"""Password hashing, token generation and privacy-preserving hashing helpers."""

import hashlib
import hmac
import secrets
from contextlib import suppress
from functools import lru_cache

from pwdlib import PasswordHash

_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password, password_hash)
    except Exception:
        return False


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash("docuflow-dummy-password")


def burn_password_check(password: str) -> None:
    """Spend comparable hashing time when the account does not exist."""
    with suppress(Exception):
        _hasher.verify(password, _dummy_hash())


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def hash_client_ip(ip_address: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), ip_address.encode("utf-8"), hashlib.sha256).hexdigest()
