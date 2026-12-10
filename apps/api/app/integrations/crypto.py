"""Authenticated encryption for integration secrets."""

import base64
import json
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_AAD = b"docuflow-integration-config-v1"
_NONCE_BYTES = 12


class IntegrationCryptoError(Exception):
    """The key is invalid or ciphertext cannot be decrypted."""


def generate_key() -> str:
    """Generate a URL-safe base64 32-byte key for environment configuration."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")


class IntegrationCrypto:
    def __init__(self, encoded_key: str) -> None:
        try:
            padded = encoded_key + "=" * (-len(encoded_key) % 4)
            raw = base64.b64decode(padded, altchars=b"-_", validate=True)
        except (ValueError, TypeError) as exc:
            raise IntegrationCryptoError("Integration encryption key is invalid.") from exc
        if len(raw) != 32:
            raise IntegrationCryptoError("Integration encryption key must be 32 bytes.")
        self._key = raw

    def encrypt(self, config: dict[str, Any]) -> str:
        nonce = os.urandom(_NONCE_BYTES)
        payload = json.dumps(config, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ciphertext = AESGCM(self._key).encrypt(nonce, payload, _AAD)
        return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")

    def decrypt(self, encoded: str) -> dict[str, Any]:
        try:
            raw = base64.urlsafe_b64decode(encoded.encode("ascii"))
            nonce, ciphertext = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
            plaintext = AESGCM(self._key).decrypt(nonce, ciphertext, _AAD)
            data = json.loads(plaintext.decode("utf-8"))
        except (ValueError, InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise IntegrationCryptoError(
                "Integration configuration could not be decrypted."
            ) from exc
        if not isinstance(data, dict):
            raise IntegrationCryptoError("Integration configuration is invalid.")
        return data
