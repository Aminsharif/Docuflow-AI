"""Object storage adapter, key and configuration tests."""

import re

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.storage import (
    LocalFilesystemStorage,
    R2ObjectStorage,
    StorageNotFound,
    build_object_key,
    create_storage,
    validate_object_key,
)


def test_build_object_key_is_random_and_normalizes_extension() -> None:
    key = build_object_key("PDF")
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", key)
    assert build_object_key("PDF") != key
    assert re.fullmatch(r"[0-9a-f]{32}", build_object_key())


@pytest.mark.parametrize("extension", ["p df", "../pdf", "pdf.exe.tmp", ""])
def test_build_object_key_rejects_bad_extensions(extension: str) -> None:
    with pytest.raises(ValueError):
        build_object_key(extension)


@pytest.mark.parametrize(
    "key",
    ["", "../escape", "/absolute", "a/../../b", "a\\b", "UPPER", "a//b", "a/", ".."],
)
def test_validate_object_key_rejects_unsafe_values(key: str) -> None:
    with pytest.raises(ValueError):
        validate_object_key(key)


async def test_local_storage_round_trip(tmp_path) -> None:
    storage = LocalFilesystemStorage(tmp_path / "objects")
    key = build_object_key("pdf")

    await storage.put(key, b"%PDF-1.7 test", content_type="application/pdf")

    assert await storage.exists(key)
    assert await storage.get(key) == b"%PDF-1.7 test"
    assert await storage.presigned_get_url(key) is None
    assert (tmp_path / "objects" / key).read_bytes() == b"%PDF-1.7 test"

    await storage.delete(key)
    assert not await storage.exists(key)
    await storage.delete(key)


async def test_local_storage_overwrites_atomically(tmp_path) -> None:
    storage = LocalFilesystemStorage(tmp_path)
    key = build_object_key("txt")

    await storage.put(key, b"first")
    await storage.put(key, b"second")

    assert await storage.get(key) == b"second"


async def test_local_storage_supports_nested_safe_keys(tmp_path) -> None:
    storage = LocalFilesystemStorage(tmp_path)
    key = "organizations/abc/documents/invoice.pdf"

    await storage.put(key, b"nested")

    assert await storage.get(key) == b"nested"


async def test_local_storage_missing_object_raises(tmp_path) -> None:
    storage = LocalFilesystemStorage(tmp_path)

    with pytest.raises(StorageNotFound):
        await storage.get(build_object_key("pdf"))


async def test_local_storage_healthcheck_creates_root(tmp_path) -> None:
    root = tmp_path / "objects"
    storage = LocalFilesystemStorage(root)

    assert await storage.healthcheck()
    assert root.is_dir()


def test_factory_returns_local_storage(tmp_path) -> None:
    settings = Settings(
        app_env="test",
        storage_backend="local",
        local_storage_path=str(tmp_path),
    )

    storage = create_storage(settings)

    assert isinstance(storage, LocalFilesystemStorage)
    assert storage.root == tmp_path.resolve()


async def test_r2_presigned_url_is_offline_and_scoped() -> None:
    settings = Settings(
        app_env="test",
        storage_backend="r2",
        r2_account_id="test-account",
        r2_access_key_id="test-access-key",
        r2_secret_access_key="test-secret-key",
        r2_bucket="docuflow-test",
        presign_ttl_seconds=120,
    )

    storage = create_storage(settings)
    assert isinstance(storage, R2ObjectStorage)

    url = await storage.presigned_get_url(build_object_key("pdf"))

    assert url is not None
    assert "docuflow-test" in url
    assert "Signature" in url
    assert "Expires" in url


def test_r2_backend_requires_credentials() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", storage_backend="r2")


def test_production_rejects_local_storage() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            app_secret_key="a" * 32,
            cookie_secure=True,
            storage_backend="local",
        )


def test_production_accepts_configured_r2() -> None:
    settings = Settings(
        app_env="production",
        app_secret_key="a" * 32,
        cookie_secure=True,
        storage_backend="r2",
        r2_account_id="account",
        r2_access_key_id="key",
        r2_secret_access_key="secret",
        r2_bucket="bucket",
    )

    assert settings.storage_backend == "r2"
