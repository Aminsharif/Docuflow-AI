"""Private object storage abstractions."""

from app.storage.base import ObjectStorage, StorageError, StorageNotFound
from app.storage.factory import create_storage
from app.storage.keys import build_object_key, validate_object_key
from app.storage.local import LocalFilesystemStorage
from app.storage.r2 import R2ObjectStorage

__all__ = [
    "LocalFilesystemStorage",
    "ObjectStorage",
    "R2ObjectStorage",
    "StorageError",
    "StorageNotFound",
    "build_object_key",
    "create_storage",
    "validate_object_key",
]
