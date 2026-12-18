"""Document deletion and age-based retention cleanup."""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.documents import DocumentStatus
from app.domain.jobs import (
    DELETE_DOCUMENT_JOB,
    EXTRACT_INVOICE_JOB,
    JobStatus,
)
from app.domain.outbox import OUTBOX_DISPATCHING, OUTBOX_FAILED, OUTBOX_PENDING
from app.domain.workflows import TERMINAL_WORKFLOW_STATUSES
from app.jobs.queue import JobQueue, PermanentJobError
from app.jobs.registry import JobHandler, JobRegistry
from app.models import (
    AuditLog,
    Document,
    IdempotencyKey,
    Job,
    OutboxEvent,
    User,
    WorkflowExecution,
)
from app.storage.base import ObjectStorage, StorageError, StorageNotFound

logger = logging.getLogger(__name__)

_DELETE_JOB_MAX_ATTEMPTS = 20


class DocumentDeletionService:
    """Request and finalize deletion of a document and its stored object.

    Phase one records a `deleting` tombstone and queues a cleanup job. The
    object is only removed by that job after the tombstone commits.
    """

    def __init__(self, session: AsyncSession, storage: ObjectStorage) -> None:
        self._db = session
        self._storage = storage

    async def request_deletion(
        self,
        document_id: uuid.UUID,
        *,
        organization_id: uuid.UUID,
        actor: User | None,
        request_id: str | None = None,
        reason: str = "user",
        job_queue: JobQueue,
    ) -> Job:
        document = await self._db.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if document is None:
            raise AppError("not_found", "Document not found.", status_code=404)

        payload = _deletion_payload(
            document,
            actor=actor,
            request_id=request_id,
            reason=reason,
        )
        dedupe_key = f"{DELETE_DOCUMENT_JOB}:{document.id}"

        if document.status == DocumentStatus.DELETING.value:
            job = await job_queue.enqueue_in_session(
                self._db,
                DELETE_DOCUMENT_JOB,
                payload,
                dedupe_key=dedupe_key,
                max_attempts=_DELETE_JOB_MAX_ATTEMPTS,
            )
            await self._db.commit()
            return job

        jobs = (
            await self._db.scalars(
                select(Job)
                .where(
                    Job.type == EXTRACT_INVOICE_JOB,
                    Job.payload_json["document_id"].astext == str(document.id),
                    Job.status.in_((JobStatus.PENDING.value, JobStatus.RUNNING.value)),
                )
                .with_for_update()
            )
        ).all()
        if any(job.status == JobStatus.RUNNING.value for job in jobs):
            raise AppError(
                "document_busy",
                "The document is currently being processed. Try again after processing finishes.",
                status_code=409,
            )

        active_events = (
            await self._db.scalars(
                select(OutboxEvent)
                .where(
                    OutboxEvent.organization_id == organization_id,
                    OutboxEvent.aggregate_type == "document",
                    OutboxEvent.aggregate_id == document.id,
                    OutboxEvent.status.in_((OUTBOX_PENDING, OUTBOX_DISPATCHING)),
                )
                .with_for_update()
            )
        ).all()
        if any(event.status == OUTBOX_DISPATCHING for event in active_events):
            raise AppError(
                "document_busy",
                "The document has an automation delivery in progress. Try again after it finishes.",
                status_code=409,
            )

        event_ids = select(OutboxEvent.id).where(
            OutboxEvent.organization_id == organization_id,
            OutboxEvent.aggregate_type == "document",
            OutboxEvent.aggregate_id == document.id,
        )
        active_executions = (
            await self._db.scalars(
                select(WorkflowExecution)
                .where(
                    WorkflowExecution.outbox_event_id.in_(event_ids),
                    WorkflowExecution.status.notin_(TERMINAL_WORKFLOW_STATUSES),
                )
                .with_for_update()
            )
        ).all()
        if any(execution.status in {"dispatched", "running"} for execution in active_executions):
            raise AppError(
                "document_busy",
                "The document has an in-flight workflow execution. Try again after it finishes.",
                status_code=409,
            )

        now = datetime.now(UTC)
        for event in active_events:
            event.status = OUTBOX_FAILED
            event.locked_at = None
            event.locked_by = None
            event.last_error = "document_deleted"
        for execution in active_executions:
            if execution.status not in TERMINAL_WORKFLOW_STATUSES:
                execution.status = "failed"
                execution.finished_at = now
                execution.response_summary = {
                    "error": "Document deleted before delivery completed."
                }

        for job in jobs:
            job.status = JobStatus.FAILED.value
            job.locked_at = None
            job.locked_by = None
            job.last_error = "document_deleted"

        if document.status != DocumentStatus.DELETING.value:
            document.status = DocumentStatus.DELETING.value
            document.version += 1

        cleanup_job = await job_queue.enqueue_in_session(
            self._db,
            DELETE_DOCUMENT_JOB,
            payload,
            dedupe_key=dedupe_key,
            max_attempts=_DELETE_JOB_MAX_ATTEMPTS,
        )
        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        return cleanup_job

    async def finalize(
        self,
        *,
        document_id: uuid.UUID,
        organization_id: uuid.UUID,
        storage_key: str,
        actor_id: uuid.UUID | None,
        request_id: str | None,
        reason: str,
    ) -> None:
        document = await self._db.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.organization_id == organization_id,
            )
            .execution_options(populate_existing=True)
        )
        if document is not None and document.status != DocumentStatus.DELETING.value:
            raise PermanentJobError(
                "invalid_state",
                "The document is not marked for deletion.",
            )

        try:
            await self._storage.delete(storage_key)
        except StorageNotFound:
            pass
        except StorageError as exc:
            raise RuntimeError("The document object could not be deleted.") from exc

        document = await self._db.scalar(
            select(Document)
            .where(
                Document.id == document_id,
                Document.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if document is None:
            await self._db.commit()
            return
        if document.status != DocumentStatus.DELETING.value:
            raise PermanentJobError(
                "invalid_state",
                "The document is not marked for deletion.",
            )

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
                Job.type == EXTRACT_INVOICE_JOB,
                Job.payload_json["document_id"].astext == str(document.id),
            )
        )
        self._db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user" if actor_id is not None else "system",
                actor_id=actor_id,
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


def build_delete_document_handler(storage: ObjectStorage) -> JobHandler:
    """Return a worker job handler that completes a tombstoned deletion."""

    async def handler(session: AsyncSession, job: Job) -> None:
        payload = dict(job.payload_json or {})
        try:
            document_id = uuid.UUID(str(payload.get("document_id")))
            organization_id = uuid.UUID(str(payload.get("organization_id")))
        except (TypeError, ValueError) as exc:
            raise PermanentJobError(
                "invalid_payload",
                "The deletion job payload is invalid.",
            ) from exc

        raw_storage_key = payload.get("storage_key")
        storage_key = str(raw_storage_key) if raw_storage_key else ""
        if not storage_key:
            raise PermanentJobError(
                "invalid_payload",
                "The deletion job does not contain a storage key.",
            )
        raw_actor_id = payload.get("actor_id")
        try:
            actor_id = uuid.UUID(str(raw_actor_id)) if raw_actor_id else None
        except (TypeError, ValueError) as exc:
            raise PermanentJobError(
                "invalid_payload",
                "The deletion job actor is invalid.",
            ) from exc
        reason = str(payload.get("reason") or "unknown")[:50]
        raw_request_id = payload.get("request_id")
        request_id = str(raw_request_id) if raw_request_id else None
        request_id = request_id[:100] if request_id else None

        service = DocumentDeletionService(session, storage)
        await service.finalize(
            document_id=document_id,
            organization_id=organization_id,
            storage_key=storage_key,
            actor_id=actor_id,
            request_id=request_id,
            reason=reason,
        )

    return handler


def _deletion_payload(
    document: Document,
    *,
    actor: User | None,
    request_id: str | None,
    reason: str,
) -> dict[str, Any]:
    return {
        "document_id": str(document.id),
        "organization_id": str(document.organization_id),
        "storage_key": document.storage_key,
        "actor_id": str(actor.id) if actor is not None else None,
        "request_id": request_id,
        "reason": reason,
    }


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
        job_queue: JobQueue | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage
        self._job_queue = job_queue or JobQueue(
            session_factory,
            settings,
            JobRegistry(),
        )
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
                    .where(
                        Document.created_at < cutoff,
                        Document.status != DocumentStatus.DELETING.value,
                    )
                    .order_by(Document.created_at, Document.id)
                    .limit(self._settings.retention_batch_size)
                )
            ).all()
        for document_id in document_ids:
            async with self._session_factory() as session:
                document = await session.get(Document, document_id)
                if document is None or document.status == DocumentStatus.DELETING.value:
                    continue
                try:
                    await DocumentDeletionService(session, self._storage).request_deletion(
                        document_id,
                        organization_id=document.organization_id,
                        actor=None,
                        reason="retention",
                        job_queue=self._job_queue,
                    )
                    cleaned += 1
                except AppError as exc:
                    await session.rollback()
                    if exc.status_code == 409:
                        logger.info(
                            "retention_document_busy",
                            extra={
                                "document_id": str(document_id),
                                "error_code": exc.code,
                            },
                        )
                    else:
                        logger.exception(
                            "retention_document_delete_failed",
                            extra={"document_id": str(document_id)},
                        )
                except Exception:
                    await session.rollback()
                    logger.exception(
                        "retention_document_delete_failed",
                        extra={"document_id": str(document_id)},
                    )
        if cleaned:
            logger.info("retention_document_deletions_queued", extra={"document_count": cleaned})
        return cleaned > 0
