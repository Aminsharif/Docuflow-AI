"""Random object-key generation and validation."""

import re
import uuid

_KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,240}$")
_EXTENSION_PATTERN = re.compile(r"^[a-z0-9]{1,10}$")


def build_object_key(extension: str | None = None) -> str:
    """Return a random key, optionally with a safe lowercase extension."""
    base = uuid.uuid4().hex
    if extension is None:
        return base

    normalized = extension.lower().lstrip(".")
    if not _EXTENSION_PATTERN.fullmatch(normalized):
        raise ValueError("Invalid object extension.")
    return f"{base}.{normalized}"


def validate_object_key(key: str) -> str:
    """Reject traversal, absolute paths and unexpected characters."""
    if (
        not key
        or not _KEY_PATTERN.fullmatch(key)
        or ".." in key
        or "\\" in key
        or key.startswith("/")
        or key.endswith("/")
        or "//" in key
    ):
        raise ValueError("Invalid object key.")
    return key
