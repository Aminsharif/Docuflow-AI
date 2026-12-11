"""Document deletion and age-based retention cleanup."""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.models import AuditLog, Document, IdempotencyKey, Job, OutboxEvent, User
from app.storage.base import ObjectStorage, StorageError, StorageNotFound

logger = logging.getLogger(__name__)


class DocumentDeletionService:
    """Delete one document, its dependent rows and its stored object."""

    def __init__(self, session: AsyncSession, storage: ObjectStorage) -> None:
        self._db = session
        self._storage = storage

    async def delete(
        self,
        document: Document,
        *,
        actor: User | None,
        organization_id: uuid.UUID,
        request_id: str | None = None,
        reason: str = "user",
    ) -> None:
        try:
            await self._storage.delete(document.storage_key)
        except StorageNotFound:
            pass
        except StorageError as exc:
            raise AppError(
                "storage_unavailable",
                "The document object could not be deleted.",
                status_code=503,
            ) from exc

        await self._db.execute(
            delete(OutboxEvent).where(
                OutboxEvent.organization_id == organization_id,
                OutboxEvent.aggregate_type == "document",
                OutboxEvent.aggregate_id == document.id,
            )
        )
        await self._db.execute(
            delete(IdempotencyKey).where(
                IdempotencyKey.organization_id == organization_id,
                IdempotencyKey.response_reference == f"document:{document.id}",
            )
        )
        await self._db.execute(
            delete(Job).where(
                Job.type == "extract_invoice",
                Job.payload_json["document_id"].astext == str(document.id),
            )
        )
        self._db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user" if actor is not None else "system",
                actor_id=actor.id if actor is not None else None,
                action="document.deleted",
                resource_type="document",
                resource_id=document.id,
                metadata_json={"reason": reason},
                request_id=request_id,
            )
        )
        await self._db.delete(document)
        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise


class RetentionCleanup:
    """Periodic deletion of documents older than the configured retention window."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        storage: ObjectStorage,
        *,
        interval_seconds: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage
        self._interval = (
            interval_seconds
            if interval_seconds is not None
            else settings.retention_cleanup_interval_seconds
        )
        self._clock = clock
        self._next_run = 0.0

    async def run_once(self, now: datetime | None = None) -> bool:
        if self._settings.document_retention_days <= 0:
            return False

        current = self._clock()
        if current < self._next_run:
            return False
        self._next_run = current + self._interval

        cutoff = (now or datetime.now(UTC)) - timedelta(days=self._settings.document_retention_days)
        cleaned = 0
        async with self._session_factory() as session:
            document_ids = (
                await session.scalars(
                    select(Document.id)
                    .where(Document.created_at < cutoff)
                    .order_by(Document.created_at, Document.id)
                    .limit(self._settings.retention_batch_size)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            service = DocumentDeletionService(session, self._storage)
            for document_id in document_ids:
                document = await session.get(Document, document_id)
                if document is None:
                    continue
                try:
                    await service.delete(
                        document,
                        actor=None,
                        organization_id=document.organization_id,
                        reason="retention",
                    )
                    cleaned += 1
                except Exception:
                    await session.rollback()
                    logger.exception(
                        "retention_document_delete_failed",
                        extra={"document_id": str(document_id)},
                    )
        if cleaned:
            logger.info("retention_documents_cleaned", extra={"document_count": cleaned})
        return cleaned > 0
