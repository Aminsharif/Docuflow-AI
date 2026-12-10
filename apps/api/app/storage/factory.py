"""Storage adapter selection."""

from app.core.config import Settings
from app.storage.base import ObjectStorage
from app.storage.local import LocalFilesystemStorage
from app.storage.r2 import R2ObjectStorage


def create_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "local":
        return LocalFilesystemStorage(settings.local_storage_path)

    account_id = settings.r2_account_id
    access_key_id = settings.r2_access_key_id
    secret_access_key = settings.r2_secret_access_key
    bucket = settings.r2_bucket
    if account_id is None or access_key_id is None or secret_access_key is None or bucket is None:
        raise ValueError("R2 storage is not fully configured.")

    endpoint = settings.r2_endpoint or f"https://{account_id}.r2.cloudflarestorage.com"
    return R2ObjectStorage(
        endpoint_url=endpoint,
        access_key_id=access_key_id,
        secret_access_key=secret_access_key,
        bucket=bucket,
        default_ttl_seconds=settings.presign_ttl_seconds,
    )
