"""Local private filesystem storage for development and tests."""

import os
import tempfile
from contextlib import suppress
from pathlib import Path

import anyio

from app.storage.base import StorageError, StorageNotFound
from app.storage.keys import validate_object_key


class LocalFilesystemStorage:
    """Stores objects under a private directory using random keys."""

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).expanduser().resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _target(self, key: str) -> Path:
        validate_object_key(key)
        target = (self._root / key).resolve()
        if not target.is_relative_to(self._root):
            raise ValueError("Invalid object key.")
        return target

    async def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> None:
        await anyio.to_thread.run_sync(self._put_sync, key, data)

    def _put_sync(self, key: str, data: bytes) -> None:
        target = self._target(key)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        file_descriptor, temporary_name = tempfile.mkstemp(
            dir=target.parent,
            prefix=".upload-",
        )
        try:
            with os.fdopen(file_descriptor, "wb") as handle:
                handle.write(data)
            os.replace(temporary_name, target)
        except Exception:
            with suppress(OSError):
                os.unlink(temporary_name)
            raise

    async def get(self, key: str) -> bytes:
        return await anyio.to_thread.run_sync(self._get_sync, key)

    def _get_sync(self, key: str) -> bytes:
        target = self._target(key)
        try:
            return target.read_bytes()
        except FileNotFoundError:
            raise StorageNotFound("Object not found.") from None
        except OSError as exc:
            raise StorageError("Storage read failed.") from exc

    async def exists(self, key: str) -> bool:
        return await anyio.to_thread.run_sync(lambda: self._target(key).is_file())

    async def delete(self, key: str) -> None:
        await anyio.to_thread.run_sync(self._delete_sync, key)

    def _delete_sync(self, key: str) -> None:
        target = self._target(key)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("Storage delete failed.") from exc

    async def presigned_get_url(
        self,
        key: str,
        *,
        expires_in: int | None = None,
    ) -> str | None:
        validate_object_key(key)
        return None

    async def healthcheck(self) -> bool:
        return await anyio.to_thread.run_sync(self._healthcheck_sync)

    def _healthcheck_sync(self) -> bool:
        try:
            self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
            file_descriptor, path = tempfile.mkstemp(dir=self._root, prefix=".health-")
            os.close(file_descriptor)
            os.unlink(path)
            return True
        except OSError:
            return False
