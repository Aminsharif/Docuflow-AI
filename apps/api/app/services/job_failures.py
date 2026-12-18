"""Terminal job failure side effects."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.documents import DocumentStatus, InvalidDocumentTransition, ensure_transition
from app.domain.jobs import EXTRACT_INVOICE_JOB
from app.models import Document, Job, OutboxEvent

logger = logging.getLogger(__name__)

_FAILED_EVENT = "document.processing_failed"


async def handle_extraction_terminal_failure(
    session: AsyncSession,
    job: Job,
    error_code: str,
) -> None:
    """Finalize an extraction failure when the queue will not retry the job.

    The processing service may already have written the failure event for an
    immediately permanent error. The event write is therefore idempotent for a
    given document version.
    """
    if job.type != EXTRACT_INVOICE_JOB:
        return
    raw_document_id = job.payload_json.get("document_id")
    try:
        document_id = uuid.UUID(str(raw_document_id))
    except (TypeError, ValueError):
        logger.warning(
            "job_failure_missing_document",
            extra={"job_id": str(job.id), "job_type": job.type},
        )
        return

    document = await session.scalar(
        select(Document).where(Document.id == document_id).with_for_update()
    )
    if document is None:
        return
    if document.status in {
        DocumentStatus.DELETING.value,
        DocumentStatus.REVIEW_REQUIRED.value,
        DocumentStatus.PENDING_APPROVAL.value,
        DocumentStatus.APPROVED.value,
        DocumentStatus.REJECTED.value,
        DocumentStatus.AUTOMATION_PENDING.value,
        DocumentStatus.AUTOMATION_FAILED.value,
        DocumentStatus.COMPLETED.value,
    }:
        logger.warning(
            "job_failure_stale_document",
            extra={
                "job_id": str(job.id),
                "document_id": str(document_id),
                "document_status": document.status,
            },
        )
        return

    if document.status in {
        DocumentStatus.UPLOADED.value,
        DocumentStatus.QUEUED.value,
        DocumentStatus.PROCESSING.value,
    }:
        try:
            ensure_transition(document.status, DocumentStatus.FAILED)
        except InvalidDocumentTransition:
            logger.warning(
                "job_failure_invalid_transition",
                extra={
                    "job_id": str(job.id),
                    "document_id": str(document_id),
                    "document_status": document.status,
                },
            )
            return
        document.status = DocumentStatus.FAILED.value
        document.version += 1

    existing = await session.scalar(
        select(OutboxEvent.id)
        .where(
            OutboxEvent.organization_id == document.organization_id,
            OutboxEvent.aggregate_type == "document",
            OutboxEvent.aggregate_id == document.id,
            OutboxEvent.event_type == _FAILED_EVENT,
            OutboxEvent.payload_json["document_version"].astext == str(document.version),
        )
        .limit(1)
    )
    if existing is not None:
        return
    session.add(
        OutboxEvent(
            organization_id=document.organization_id,
            aggregate_type="document",
            aggregate_id=document.id,
            event_type=_FAILED_EVENT,
            payload_json={
                "document_id": str(document.id),
                "document_version": document.version,
                "error_code": error_code,
            },
            status="pending",
            attempts=0,
        )
    )
