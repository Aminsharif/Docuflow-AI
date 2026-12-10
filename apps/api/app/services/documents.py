"""Document upload service."""

import uuid
from contextlib import suppress

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.domain.jobs import EXTRACT_INVOICE_JOB
from app.jobs.queue import JobQueue
from app.models import Document, Organization, User
from app.repositories.documents import DocumentRepository
from app.services.file_validation import validate_upload
from app.storage.base import ObjectStorage, StorageError
from app.storage.keys import build_object_key


class DocumentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: ObjectStorage,
        job_queue: JobQueue | None = None,
    ) -> None:
        self._db = session
        self._settings = settings
        self._storage = storage
        self._job_queue = job_queue
        self._documents = DocumentRepository(session)

    async def list_for_organization(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
        status: DocumentStatus | None = None,
    ) -> tuple[list[Document], int]:
        return await self._documents.list_for_organization(
            organization_id,
            limit=limit,
            offset=offset,
            status=status,
        )

    async def transition(
        self,
        document: Document,
        target: DocumentStatus,
    ) -> Document:
        try:
            ensure_transition(document.status, target)
        except InvalidDocumentTransition as exc:
            raise AppError(
                "invalid_transition",
                str(exc),
                status_code=409,
                details={"from": document.status, "to": target.value},
            ) from exc

        document.status = target.value
        document.version += 1
        await self._db.commit()
        await self._db.refresh(document)
        return document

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
            status=(
                DocumentStatus.QUEUED.value
                if self._job_queue is not None
                else DocumentStatus.UPLOADED.value
            ),
        )
        self._db.add(document)
        await self._db.flush()

        if self._job_queue is not None:
            await self._job_queue.enqueue_in_session(
                self._db,
                EXTRACT_INVOICE_JOB,
                {"document_id": str(document.id)},
            )

        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            with suppress(Exception):
                await self._storage.delete(storage_key)
            raise

        await self._db.refresh(document)
        return document
