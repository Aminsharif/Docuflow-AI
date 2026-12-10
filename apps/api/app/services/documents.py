"""Document upload service."""

from contextlib import suppress

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import DocumentStatus
from app.models import Document, Organization, User
from app.services.file_validation import validate_upload
from app.storage.base import ObjectStorage, StorageError
from app.storage.keys import build_object_key


class DocumentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: ObjectStorage,
    ) -> None:
        self._db = session
        self._settings = settings
        self._storage = storage

    async def upload(
        self,
        *,
        organization: Organization,
        uploaded_by: User,
        upload: UploadFile,
    ) -> Document:
        max_bytes = self._settings.max_upload_mb * 1024 * 1024
        try:
            data = await upload.read(max_bytes + 1)
        finally:
            await upload.close()

        validated = await validate_upload(
            filename=upload.filename,
            declared_mime=upload.content_type,
            data=data,
            settings=self._settings,
        )

        storage_key = build_object_key(validated.extension)
        try:
            await self._storage.put(
                storage_key,
                validated.data,
                content_type=validated.mime_type,
            )
        except StorageError as exc:
            raise AppError(
                "storage_unavailable",
                "The document could not be stored.",
                status_code=503,
            ) from exc

        document = Document(
            organization_id=organization.id,
            uploaded_by=uploaded_by.id,
            storage_key=storage_key,
            filename=validated.filename,
            mime_type=validated.mime_type,
            size_bytes=len(validated.data),
            checksum=validated.checksum,
            page_count=validated.page_count,
            status=DocumentStatus.UPLOADED.value,
        )
        self._db.add(document)

        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            with suppress(Exception):
                await self._storage.delete(storage_key)
            raise

        await self._db.refresh(document)
        return document
