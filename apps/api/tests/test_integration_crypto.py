"""Integration encryption tests."""

import base64

import pytest

from app.integrations.crypto import (
    IntegrationCrypto,
    IntegrationCryptoError,
    generate_key,
)

KEY = base64.urlsafe_b64encode(b"k" * 32).decode("ascii")


def test_encrypt_decrypt_roundtrip() -> None:
    crypto = IntegrationCrypto(KEY)
    config = {
        "webhook_url": "https://n8n.example.com/webhook/token",
        "signing_secret": "super-secret",
    }

    encrypted = crypto.encrypt(config)

    assert "n8n.example.com" not in encrypted
    assert "super-secret" not in encrypted
    assert crypto.decrypt(encrypted) == config


def test_wrong_key_cannot_decrypt() -> None:
    encrypted = IntegrationCrypto(KEY).encrypt({"webhook_url": "https://example.com"})
    other = IntegrationCrypto(base64.urlsafe_b64encode(b"z" * 32).decode("ascii"))

    with pytest.raises(IntegrationCryptoError):
        other.decrypt(encrypted)


def test_tampered_ciphertext_is_rejected() -> None:
    crypto = IntegrationCrypto(KEY)
    encrypted = crypto.encrypt({"webhook_url": "https://example.com"})
    tampered = encrypted[:-2] + ("AA" if encrypted[-2:] != "AA" else "BB")

    with pytest.raises(IntegrationCryptoError):
        crypto.decrypt(tampered)


def test_invalid_key_length_is_rejected() -> None:
    with pytest.raises(IntegrationCryptoError):
        IntegrationCrypto(base64.urlsafe_b64encode(b"short").decode("ascii"))


def test_generated_key_is_32_bytes() -> None:
    key = generate_key()
    raw = base64.urlsafe_b64decode(key)

    assert len(raw) == 32
