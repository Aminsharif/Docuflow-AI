"""Cloudflare R2 / S3-compatible storage adapter."""

from typing import Any

import anyio
from botocore.exceptions import BotoCoreError, ClientError

from app.storage.base import StorageError, StorageNotFound
from app.storage.keys import validate_object_key


class R2ObjectStorage:
    """Private S3-compatible bucket access with short-lived presigned URLs."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        bucket: str,
        default_ttl_seconds: int = 300,
    ) -> None:
        import boto3
        from botocore.config import Config

        self._bucket = bucket
        self._default_ttl = default_ttl_seconds
        self._client: Any = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name="auto",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=3,
                read_timeout=15,
                retries={"max_attempts": 3, "mode": "standard"},
            ),
        )

    @staticmethod
    def _is_not_found(exc: ClientError) -> bool:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        return code in {"404", "NoSuchKey", "NotFound"}

    async def put(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
    ) -> None:
        validate_object_key(key)
        try:
            await anyio.to_thread.run_sync(
                self._put_sync,
                key,
                data,
                content_type,
            )
        except ClientError as exc:
            raise StorageError("Storage write failed.") from exc
        except BotoCoreError as exc:
            raise StorageError("Storage write failed.") from exc

    def _put_sync(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    async def get(self, key: str) -> bytes:
        validate_object_key(key)
        try:
            return await anyio.to_thread.run_sync(self._get_sync, key)
        except ClientError as exc:
            if self._is_not_found(exc):
                raise StorageNotFound("Object not found.") from exc
            raise StorageError("Storage read failed.") from exc
        except BotoCoreError as exc:
            raise StorageError("Storage read failed.") from exc

    def _get_sync(self, key: str) -> bytes:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        body: bytes = response["Body"].read()
        return body

    async def exists(self, key: str) -> bool:
        validate_object_key(key)
        try:
            return await anyio.to_thread.run_sync(self._exists_sync, key)
        except ClientError as exc:
            if self._is_not_found(exc):
                return False
            raise StorageError("Storage check failed.") from exc
        except BotoCoreError as exc:
            raise StorageError("Storage check failed.") from exc

    def _exists_sync(self, key: str) -> bool:
        self._client.head_object(Bucket=self._bucket, Key=key)
        return True

    async def delete(self, key: str) -> None:
        validate_object_key(key)
        try:
            await anyio.to_thread.run_sync(self._delete_sync, key)
        except ClientError as exc:
            raise StorageError("Storage delete failed.") from exc
        except BotoCoreError as exc:
            raise StorageError("Storage delete failed.") from exc

    def _delete_sync(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    async def presigned_get_url(
        self,
        key: str,
        *,
        expires_in: int | None = None,
    ) -> str | None:
        validate_object_key(key)
        expires = expires_in if expires_in is not None else self._default_ttl
        try:
            url: str = self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._bucket, "Key": key},
                ExpiresIn=expires,
            )
            return url
        except BotoCoreError as exc:
            raise StorageError("Could not create a download URL.") from exc

    async def healthcheck(self) -> bool:
        try:
            return await anyio.to_thread.run_sync(self._healthcheck_sync)
        except (ClientError, BotoCoreError):
            return False

    def _healthcheck_sync(self) -> bool:
        self._client.head_bucket(Bucket=self._bucket)
        return True
