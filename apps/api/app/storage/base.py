"""Object storage contract shared by local and R2 adapters."""

from typing import Protocol


class StorageError(Exception):
    """Safe, caller-facing storage failure (no provider details)."""


class StorageNotFound(StorageError):
    """The requested object does not exist."""


class ObjectStorage(Protocol):
    async def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def exists(self, key: str) -> bool: ...

    async def delete(self, key: str) -> None: ...

    async def presigned_get_url(
        self,
        key: str,
        *,
        expires_in: int | None = None,
    ) -> str | None:
        """Return a short-lived URL, or None when the adapter cannot presign."""
        ...

    async def healthcheck(self) -> bool: ...
