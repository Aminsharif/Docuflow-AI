"""Extraction orchestration and job handler."""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.extraction.base import (
    DocumentTextExtractor,
    ExtractionError,
    InvoiceExtractionProvider,
)
from app.extraction.errors import ProviderError, ProviderNotConfiguredError
from app.extraction.ocr import OCRProvider
from app.extraction.openai_providers import (
    OpenAIInvoiceExtractionProvider,
    OpenAIVisionOCRProvider,
)
from app.extraction.pdf import PyMuPDFTextExtractor
from app.extraction.schemas import SCHEMA_VERSION
from app.jobs.queue import PermanentJobError
from app.jobs.registry import JobHandler
from app.models import Document, ExtractionRun, Job, OutboxEvent
from app.services.extraction_persistence import ExtractionPersistenceService
from app.services.validation import ValidationService
from app.storage.base import ObjectStorage, StorageError, StorageNotFound
from app.storage.factory import create_storage

logger = logging.getLogger(__name__)

_TERMINAL_OR_REVIEW_STATES = {
    DocumentStatus.REVIEW_REQUIRED,
    DocumentStatus.PENDING_APPROVAL,
    DocumentStatus.APPROVED,
    DocumentStatus.REJECTED,
    DocumentStatus.AUTOMATION_PENDING,
    DocumentStatus.AUTOMATION_FAILED,
    DocumentStatus.COMPLETED,
}


class DocumentProcessingService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: ObjectStorage,
        text_extractor: DocumentTextExtractor,
        ocr_provider: OCRProvider | None,
        extraction_provider: InvoiceExtractionProvider | None,
        *,
        provider_name: str = "openai",
        model: str = "unknown",
    ) -> None:
        self._db = session
        self._settings = settings
        self._storage = storage
        self._text_extractor = text_extractor
        self._ocr_provider = ocr_provider
        self._extraction_provider = extraction_provider
        self._provider_name = provider_name
        self._model = model
        self._persistence = ExtractionPersistenceService(session)
        self._validation = ValidationService(session, settings)

    async def process(self, document_id: uuid.UUID) -> None:
        document = await self._db.get(Document, document_id)
        if document is None:
            raise PermanentJobError("document_missing", "Document no longer exists.")

        if await self._already_processed(document):
            return

        await self._begin(document)
        run: ExtractionRun | None = None
        run_completed = False
        try:
            data = await self._storage.get(document.storage_key)
            text, page_count = await self._extract_text(document, data)
            if not text.strip():
                raise PermanentJobError(
                    "no_text_extracted",
                    "The document produced no text for extraction.",
                )
            if self._extraction_provider is None:
                raise PermanentJobError(
                    "provider_not_configured",
                    "The invoice extraction provider is not configured.",
                )

            run = await self._persistence.start_run(
                document.id,
                provider=self._provider_name,
                model=self._model,
                schema_version=SCHEMA_VERSION,
                page_count=page_count,
            )
            extraction = await self._extraction_provider.extract(
                text,
                page_count=page_count,
            )
            self._advance(document, DocumentStatus.REVIEW_REQUIRED)
            invoice = await self._persistence.complete_run(run, extraction)
            run_completed = True
            await self._validation.store_for_invoice(invoice)
            logger.info(
                "document_processed",
                extra={"document_id": str(document.id)},
            )
        except Exception as exc:
            code, message, retryable = self._classify(exc)
            if run is not None and not run_completed:
                try:
                    await self._persistence.fail_run(run, code=code, message=message)
                except Exception:
                    logger.exception(
                        "extraction_run_failure_not_recorded",
                        extra={"document_id": str(document.id)},
                    )
            await self._mark_failed(
                document,
                code=code,
                message=message,
                terminal=not retryable,
            )
            logger.warning(
                "document_processing_failed",
                extra={
                    "document_id": str(document.id),
                    "error_code": code,
                    "exception_type": type(exc).__name__,
                },
            )
            if retryable:
                raise
            raise PermanentJobError(code, message) from exc

    async def _already_processed(self, document: Document) -> bool:
        invoice = await self._persistence.get_invoice(document.id)
        if invoice is None:
            return False
        if document.status == DocumentStatus.PROCESSING.value:
            try:
                self._advance(document, DocumentStatus.REVIEW_REQUIRED)
                await self._db.commit()
            except InvalidDocumentTransition:
                await self._db.rollback()
            await self._validation.ensure_for_invoice(invoice)
            return True
        if document.status == DocumentStatus.REVIEW_REQUIRED.value:
            await self._validation.ensure_for_invoice(invoice)
            return True
        return document.status in {state.value for state in _TERMINAL_OR_REVIEW_STATES}

    async def _begin(self, document: Document) -> None:
        status = DocumentStatus(document.status)
        try:
            if status is DocumentStatus.FAILED:
                self._advance(document, DocumentStatus.QUEUED)
                status = DocumentStatus.QUEUED
            if status is DocumentStatus.UPLOADED:
                self._advance(document, DocumentStatus.QUEUED)
                status = DocumentStatus.QUEUED
            if status is DocumentStatus.QUEUED:
                self._advance(document, DocumentStatus.PROCESSING)
            elif status is DocumentStatus.PROCESSING:
                pass
            elif status is DocumentStatus.REVIEW_REQUIRED:
                self._advance(document, DocumentStatus.PROCESSING)
            else:
                raise PermanentJobError(
                    "invalid_state",
                    f"Document state {document.status} cannot be processed.",
                )
            await self._db.commit()
            await self._db.refresh(document)
        except InvalidDocumentTransition as exc:
            await self._db.rollback()
            raise PermanentJobError("invalid_transition", str(exc)) from exc

    def _advance(self, document: Document, target: DocumentStatus) -> None:
        ensure_transition(document.status, target)
        document.status = target.value
        document.version += 1

    async def _mark_failed(
        self,
        document: Document,
        *,
        code: str,
        message: str,
        terminal: bool,
    ) -> None:
        try:
            transitioned = document.status != DocumentStatus.FAILED.value
            if transitioned:
                self._advance(document, DocumentStatus.FAILED)
            if transitioned and terminal:
                self._db.add(
                    OutboxEvent(
                        organization_id=document.organization_id,
                        aggregate_type="document",
                        aggregate_id=document.id,
                        event_type="document.processing_failed",
                        payload_json={
                            "document_id": str(document.id),
                            "document_version": document.version,
                            "error_code": code,
                        },
                        status="pending",
                        attempts=0,
                        available_at=datetime.now(UTC),
                    )
                )
            await self._db.commit()
        except Exception:
            await self._db.rollback()

    async def _extract_text(self, document: Document, data: bytes) -> tuple[str, int]:
        page_count = document.page_count
        if document.mime_type == "application/pdf":
            extracted = await self._text_extractor.extract(data)
            page_count = extracted.page_count
            if extracted.text.strip() and not extracted.is_likely_scanned:
                return extracted.text, page_count

        if self._ocr_provider is None:
            raise PermanentJobError(
                "ocr_not_configured",
                "OCR is required for this document but is not configured.",
            )
        ocr = await self._ocr_provider.recognize(data, document.mime_type)
        return ocr.text, ocr.page_count or page_count

    @staticmethod
    def _classify(exc: Exception) -> tuple[str, str, bool]:
        if isinstance(exc, PermanentJobError):
            return exc.code, exc.message, False
        if isinstance(exc, ExtractionError):
            return exc.code, exc.message, exc.retryable
        if isinstance(exc, ProviderError):
            return exc.code, exc.message, exc.retryable
        if isinstance(exc, StorageNotFound):
            return "document_content_missing", "The stored document is missing.", False
        if isinstance(exc, StorageError):
            return "storage_unavailable", "Object storage is unavailable.", True
        return "processing_failed", "Document processing failed.", True


def build_extract_invoice_handler(
    settings: Settings,
    *,
    storage: ObjectStorage | None = None,
    text_extractor: DocumentTextExtractor | None = None,
    ocr_provider: OCRProvider | None = None,
    extraction_provider: InvoiceExtractionProvider | None = None,
) -> JobHandler:
    resolved_storage = storage or create_storage(settings)
    resolved_text = text_extractor or PyMuPDFTextExtractor(settings)

    resolved_ocr = ocr_provider
    if resolved_ocr is None:
        try:
            resolved_ocr = OpenAIVisionOCRProvider(settings)
        except ProviderNotConfiguredError:
            resolved_ocr = None

    resolved_extraction = extraction_provider
    if resolved_extraction is None:
        try:
            resolved_extraction = OpenAIInvoiceExtractionProvider(settings)
        except ProviderNotConfiguredError:
            resolved_extraction = None

    async def handler(session: AsyncSession, job: Job) -> None:
        raw_document_id = job.payload_json.get("document_id")
        try:
            document_id = uuid.UUID(str(raw_document_id))
        except ValueError as exc:
            raise PermanentJobError(
                "invalid_payload",
                "The job payload does not contain a valid document id.",
            ) from exc

        service = DocumentProcessingService(
            session,
            settings,
            resolved_storage,
            resolved_text,
            resolved_ocr,
            resolved_extraction,
            provider_name="openai",
            model=settings.openai_model or "unknown",
        )
        await service.process(document_id)

    return handler
