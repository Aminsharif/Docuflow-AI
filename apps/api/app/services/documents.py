"""Document upload service."""

import uuid
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.domain.jobs import EXTRACT_INVOICE_JOB, extraction_dedupe_key
from app.jobs.queue import JobQueue
from app.models import AuditLog, Document, IdempotencyKey, Invoice, Organization, User
from app.repositories.documents import DocumentRepository
from app.schemas.documents import DocumentResponse
from app.services.file_validation import validate_upload
from app.storage.base import ObjectStorage, StorageError
from app.storage.keys import build_object_key

_UPLOAD_OPERATION = "documents.upload"
_IDEMPOTENCY_TTL = timedelta(hours=24)
_MAX_IDEMPOTENCY_KEY = 200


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
        search: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> tuple[list[tuple[Document, Invoice | None]], int]:
        return await self._documents.list_for_organization(
            organization_id,
            limit=limit,
            offset=offset,
            status=status,
            search=search,
            date_from=date_from,
            date_to=date_to,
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
        idempotency_key: str | None = None,
        request_id: str | None = None,
        allow_duplicate: bool = False,
    ) -> Document:
        key = _normalize_key(idempotency_key)
        if key is not None:
            replayed = await self._replay(organization.id, key)
            if replayed is not None:
                return replayed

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

        if not allow_duplicate:
            duplicate = await self._db.scalar(
                select(Document)
                .where(
                    Document.organization_id == organization.id,
                    Document.checksum == validated.checksum,
                    Document.status != DocumentStatus.DELETING.value,
                )
                .order_by(Document.created_at.asc(), Document.id.asc())
                .limit(1)
            )
            if duplicate is not None:
                raise AppError(
                    "duplicate_document",
                    "This file was already uploaded to this organization.",
                    status_code=409,
                    details={
                        "document_id": str(duplicate.id),
                        "filename": duplicate.filename,
                    },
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
                dedupe_key=extraction_dedupe_key(document.id),
            )

        self._db.add(
            AuditLog(
                organization_id=organization.id,
                actor_type="user",
                actor_id=uploaded_by.id,
                action="document.uploaded",
                resource_type="document",
                resource_id=document.id,
                metadata_json={
                    "filename": document.filename,
                    "size_bytes": document.size_bytes,
                    "page_count": document.page_count,
                    "checksum": document.checksum,
                },
                request_id=request_id,
            )
        )

        if key is not None:
            response = DocumentResponse.model_validate(document)
            self._db.add(
                IdempotencyKey(
                    organization_id=organization.id,
                    key=key,
                    operation=_UPLOAD_OPERATION,
                    response_reference=f"document:{document.id}",
                    response_json=response.model_dump(mode="json"),
                    expires_at=datetime.now(UTC) + _IDEMPOTENCY_TTL,
                )
            )

        try:
            await self._db.commit()
        except IntegrityError as exc:
            await self._db.rollback()
            with suppress(Exception):
                await self._storage.delete(storage_key)
            if key is not None:
                replayed = await self._replay(organization.id, key)
                if replayed is not None:
                    return replayed
            raise AppError(
                "upload_conflict",
                "The upload conflicted with another request. Try again.",
                status_code=409,
            ) from exc

        await self._db.refresh(document)
        return document

    async def _replay(
        self,
        organization_id: uuid.UUID,
        key: str,
    ) -> Document | None:
        stored = await self._db.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.organization_id == organization_id,
                IdempotencyKey.key == key,
            )
        )
        if stored is None:
            return None
        if stored.operation != _UPLOAD_OPERATION:
            raise AppError(
                "idempotency_conflict",
                "This idempotency key was already used for a different action.",
                status_code=409,
                details={"existing_operation": stored.operation},
            )
        if stored.expires_at <= datetime.now(UTC):
            await self._db.delete(stored)
            await self._db.commit()
            return None
        if not stored.response_reference or not stored.response_reference.startswith("document:"):
            raise AppError(
                "idempotency_conflict",
                "This idempotency key has no replayable response.",
                status_code=409,
            )
        document_id = uuid.UUID(stored.response_reference.split(":", 1)[1])
        return await self._documents.get_by_id(document_id)


def _normalize_key(value: str | None) -> str | None:
    if value is None:
        return None
    key = value.strip()
    if not key:
        return None
    if len(key) > _MAX_IDEMPOTENCY_KEY:
        raise AppError(
            "invalid_idempotency_key",
            f"Idempotency-Key must be at most {_MAX_IDEMPOTENCY_KEY} characters.",
            status_code=400,
        )
    return key
