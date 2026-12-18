"""Document processing orchestration and job handler tests."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.domain.documents import DocumentStatus
from app.domain.jobs import EXTRACT_INVOICE_JOB, JobStatus
from app.extraction.base import ExtractedText, PageText
from app.extraction.errors import ProviderError
from app.extraction.ocr import OCRResult
from app.extraction.schemas import InvoiceExtractionV1
from app.jobs.queue import JobQueue, PermanentJobError
from app.jobs.registry import JobRegistry
from app.models import (
    Document,
    ExtractionRun,
    Invoice,
    Job,
    Organization,
    OutboxEvent,
    User,
    ValidationResult,
)
from app.services.job_failures import handle_extraction_terminal_failure
from app.services.processing import DocumentProcessingService, build_extract_invoice_handler
from app.storage.local import LocalFilesystemStorage

PDF_BYTES = b"%PDF-1.7\nfake invoice content"


def _extraction() -> InvoiceExtractionV1:
    return InvoiceExtractionV1.model_validate(
        {
            "document_type": "invoice",
            "vendor": {"name": "Example Supplies Ltd", "address": None, "tax_id": None},
            "invoice_number": "DEMO-2001",
            "invoice_date": "2026-02-01",
            "due_date": None,
            "purchase_order_number": None,
            "currency": "usd",
            "subtotal": "10.00",
            "discount_total": None,
            "tax_total": "1.00",
            "total": "11.00",
            "payment_terms": None,
            "line_items": [],
            "extraction_metadata": {
                "provider": "openai",
                "model": "test-model",
                "schema_version": "1.0",
                "processed_at": datetime(2026, 12, 10, tzinfo=UTC).isoformat(),
                "page_count": 1,
            },
        }
    )


class FakeTextExtractor:
    def __init__(self, *, text: str = "Invoice DEMO-2001 total 11.00", scanned: bool = False):
        self.text = text
        self.scanned = scanned
        self.calls = 0

    async def extract(self, data: bytes) -> ExtractedText:
        self.calls += 1
        return ExtractedText(
            pages=(PageText(page_number=1, text=self.text),),
            page_count=1,
            char_count=len(self.text),
            is_likely_scanned=self.scanned,
        )


class FakeOCR:
    def __init__(self, *, text: str = ""):
        self.text = text
        self.calls = 0

    async def recognize(self, data: bytes, mime_type: str) -> OCRResult:
        self.calls += 1
        return OCRResult(
            pages=(PageText(page_number=1, text=self.text),),
            provider="fake",
            model="fake-ocr",
        )


class FakeProvider:
    def __init__(self, *, failures: int = 0):
        self.failures = failures
        self.calls = 0
        self.seen_text: str | None = None

    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1:
        self.calls += 1
        self.seen_text = text
        if self.calls <= self.failures:
            raise ProviderError("provider_timeout", "The provider timed out.", retryable=True)
        return _extraction()


class MismatchProvider(FakeProvider):
    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1:
        self.calls += 1
        self.seen_text = text
        return _extraction().model_copy(update={"total": Decimal("12.00")})


class PermanentFailProvider(FakeProvider):
    async def extract(self, text: str, *, page_count: int) -> InvoiceExtractionV1:
        raise ProviderError(
            "provider_not_configured", "Provider is not configured.", retryable=False
        )


async def _make_document(
    session: AsyncSession,
    storage: LocalFilesystemStorage,
    *,
    status: str = DocumentStatus.QUEUED.value,
    mime_type: str = "application/pdf",
) -> Document:
    user = User(
        email=f"process-{uuid.uuid4().hex[:8]}@example.com",
        password_hash="not-a-real-hash",
        display_name="Process",
    )
    organization = Organization(
        name="Process Org",
        slug=f"process-{uuid.uuid4().hex[:8]}",
    )
    session.add_all([user, organization])
    await session.flush()

    storage_key = f"documents/{uuid.uuid4().hex}.pdf"
    await storage.put(storage_key, PDF_BYTES)
    document = Document(
        organization_id=organization.id,
        uploaded_by=user.id,
        storage_key=storage_key,
        filename="invoice.pdf",
        mime_type=mime_type,
        size_bytes=len(PDF_BYTES),
        checksum="b" * 64,
        page_count=1,
        status=status,
    )
    session.add(document)
    await session.commit()
    return document


def _service(
    session: AsyncSession,
    storage: LocalFilesystemStorage,
    *,
    text_extractor: FakeTextExtractor | None = None,
    ocr: FakeOCR | None = None,
    provider: FakeProvider | None = None,
) -> DocumentProcessingService:
    return DocumentProcessingService(
        session,
        Settings(app_env="test"),
        storage,
        text_extractor or FakeTextExtractor(),
        ocr,
        provider or FakeProvider(),
        provider_name="openai",
        model="test-model",
    )


async def test_process_persists_invoice_and_moves_to_review(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    provider = FakeProvider()

    await _service(db_session, storage, provider=provider).process(document.id)

    await db_session.refresh(document)
    assert document.status == DocumentStatus.REVIEW_REQUIRED.value
    assert provider.seen_text is not None

    run = await db_session.scalar(
        select(ExtractionRun).where(ExtractionRun.document_id == document.id)
    )
    assert run is not None
    assert run.status == "succeeded"
    invoice = await db_session.scalar(select(Invoice).where(Invoice.document_id == document.id))
    assert invoice is not None
    assert invoice.invoice_number == "DEMO-2001"
    assert invoice.invoice_date == date(2026, 2, 1)


async def test_process_persists_validation_findings(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)

    await _service(db_session, storage, provider=MismatchProvider()).process(document.id)

    results = list(
        (
            await db_session.scalars(
                select(ValidationResult).where(ValidationResult.document_id == document.id)
            )
        ).all()
    )
    assert len(results) == 1
    assert results[0].rule_code == "totals.arithmetic_mismatch"
    assert results[0].severity == "error"


async def test_process_from_uploaded_queues_first(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(
        db_session,
        storage,
        status=DocumentStatus.UPLOADED.value,
    )

    await _service(db_session, storage).process(document.id)

    await db_session.refresh(document)
    assert document.status == DocumentStatus.REVIEW_REQUIRED.value
    assert document.version == 4


async def test_scanned_pdf_uses_ocr_text(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    ocr = FakeOCR(text="Invoice DEMO-3001 total 22.00")
    provider = FakeProvider()

    await _service(
        db_session,
        storage,
        text_extractor=FakeTextExtractor(text="", scanned=True),
        ocr=ocr,
        provider=provider,
    ).process(document.id)

    assert ocr.calls == 1
    assert provider.seen_text == "Invoice DEMO-3001 total 22.00"
    await db_session.refresh(document)
    assert document.status == DocumentStatus.REVIEW_REQUIRED.value


async def test_retryable_failure_marks_document_failed_then_can_retry(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    provider = FakeProvider(failures=1)

    with pytest.raises(ProviderError):
        await _service(db_session, storage, provider=provider).process(document.id)

    await db_session.refresh(document)
    assert document.status == DocumentStatus.FAILED.value
    runs = list(
        (
            await db_session.scalars(
                select(ExtractionRun).where(ExtractionRun.document_id == document.id)
            )
        ).all()
    )
    assert len(runs) == 1
    assert runs[0].status == "failed"
    assert runs[0].error_code == "provider_timeout"
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Invoice).where(Invoice.document_id == document.id)
        )
        == 0
    )

    await _service(db_session, storage, provider=provider).process(document.id)

    await db_session.refresh(document)
    assert document.status == DocumentStatus.REVIEW_REQUIRED.value
    assert (
        await db_session.scalar(
            select(func.count()).select_from(Invoice).where(Invoice.document_id == document.id)
        )
        == 1
    )


async def test_permanent_failure_emits_processing_failed_event(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)

    with pytest.raises(PermanentJobError):
        await _service(
            db_session,
            storage,
            provider=PermanentFailProvider(),
        ).process(document.id)

    event = await db_session.scalar(
        select(OutboxEvent).where(
            OutboxEvent.aggregate_id == document.id,
            OutboxEvent.event_type == "document.processing_failed",
        )
    )
    assert event is not None
    assert event.payload_json["document_id"] == str(document.id)
    assert event.payload_json["error_code"] == "provider_not_configured"


async def test_retryable_failure_does_not_emit_event(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)

    with pytest.raises(ProviderError):
        await _service(
            db_session,
            storage,
            provider=FakeProvider(failures=1),
        ).process(document.id)

    count = await db_session.scalar(
        select(func.count()).select_from(OutboxEvent).where(OutboxEvent.aggregate_id == document.id)
    )
    assert count == 0


async def test_permanent_failure_is_not_retryable(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    text_extractor = FakeTextExtractor(text="   ")

    with pytest.raises(PermanentJobError) as caught:
        await _service(
            db_session,
            storage,
            text_extractor=text_extractor,
            ocr=FakeOCR(text="  "),
        ).process(document.id)

    assert caught.value.code == "no_text_extracted"
    await db_session.refresh(document)
    assert document.status == DocumentStatus.FAILED.value
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ExtractionRun)
            .where(ExtractionRun.document_id == document.id)
        )
        == 0
    )


async def test_missing_provider_is_permanent_and_recorded(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    service = DocumentProcessingService(
        db_session,
        Settings(app_env="test"),
        storage,
        FakeTextExtractor(),
        None,
        None,
    )

    with pytest.raises(PermanentJobError) as caught:
        await service.process(document.id)

    assert caught.value.code == "provider_not_configured"
    await db_session.refresh(document)
    assert document.status == DocumentStatus.FAILED.value


async def test_missing_document_is_permanent(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    service = _service(db_session, LocalFilesystemStorage(tmp_path / "storage"))

    with pytest.raises(PermanentJobError) as caught:
        await service.process(uuid.uuid4())

    assert caught.value.code == "document_missing"


async def test_already_processed_document_is_idempotent(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    document = await _make_document(db_session, storage)
    provider = FakeProvider()
    service = _service(db_session, storage, provider=provider)

    await service.process(document.id)
    await service.process(document.id)

    assert provider.calls == 1
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(ExtractionRun)
            .where(ExtractionRun.document_id == document.id)
        )
        == 1
    )


async def test_handler_rejects_invalid_payload(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    handler = build_extract_invoice_handler(
        Settings(app_env="test"),
        storage=LocalFilesystemStorage(tmp_path / "storage"),
        text_extractor=FakeTextExtractor(),
        extraction_provider=FakeProvider(),
    )

    with pytest.raises(PermanentJobError) as caught:
        await handler(db_session, Job(type=EXTRACT_INVOICE_JOB, payload_json={}))

    assert caught.value.code == "invalid_payload"


@pytest.fixture
async def queue_factory(
    test_database_url: str,
    migrated_database: None,
) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE TABLE documents, jobs, invitations, organization_members, "
                "sessions, users, organizations RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()


async def test_queue_retries_transient_provider_failure(
    queue_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    async with queue_factory() as session:
        document = await _make_document(
            session,
            storage,
            status=DocumentStatus.UPLOADED.value,
        )
        document_id = document.id

    provider = FakeProvider(failures=1)
    settings = Settings(
        app_env="test",
        job_max_attempts=3,
        job_retry_base_seconds=1,
        job_retry_max_seconds=1,
        job_lease_seconds=60,
        openai_api_key=None,
        openai_model=None,
    )
    registry = JobRegistry(
        {
            EXTRACT_INVOICE_JOB: build_extract_invoice_handler(
                settings,
                storage=storage,
                text_extractor=FakeTextExtractor(),
                extraction_provider=provider,
            )
        }
    )
    queue = JobQueue(
        queue_factory,
        settings,
        registry,
        worker_id="processing-test",
        on_terminal_failure=handle_extraction_terminal_failure,
    )
    job = await queue.enqueue(EXTRACT_INVOICE_JOB, {"document_id": str(document_id)})

    assert await queue.run_once() is True
    async with queue_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        assert stored.status == JobStatus.PENDING.value
        document = await session.get(Document, document_id)
        assert document is not None
        assert document.status == DocumentStatus.FAILED.value

    assert await queue.run_once(datetime.now(UTC) + timedelta(seconds=5)) is True
    async with queue_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        assert stored.status == JobStatus.SUCCEEDED.value
        assert stored.attempts == 2
        document = await session.get(Document, document_id)
        assert document is not None
        assert document.status == DocumentStatus.REVIEW_REQUIRED.value
        assert (
            await session.scalar(
                select(func.count()).select_from(Invoice).where(Invoice.document_id == document_id)
            )
            == 1
        )


async def test_queue_fails_permanently_without_provider(
    queue_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    async with queue_factory() as session:
        document = await _make_document(
            session,
            storage,
            status=DocumentStatus.UPLOADED.value,
        )
        document_id = document.id

    settings = Settings(
        app_env="test",
        job_max_attempts=3,
        job_retry_base_seconds=1,
        job_retry_max_seconds=1,
        job_lease_seconds=60,
        openai_api_key=None,
        openai_model=None,
    )
    registry = JobRegistry(
        {
            EXTRACT_INVOICE_JOB: build_extract_invoice_handler(
                settings,
                storage=storage,
                text_extractor=FakeTextExtractor(),
            )
        }
    )
    queue = JobQueue(
        queue_factory,
        settings,
        registry,
        worker_id="processing-test",
        on_terminal_failure=handle_extraction_terminal_failure,
    )
    job = await queue.enqueue(EXTRACT_INVOICE_JOB, {"document_id": str(document_id)})

    assert await queue.run_once() is True
    async with queue_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        assert stored.status == JobStatus.FAILED.value
        assert stored.attempts == 1
        document = await session.get(Document, document_id)
        assert document is not None
        assert document.status == DocumentStatus.FAILED.value
        assert (
            await session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.aggregate_id == document_id,
                    OutboxEvent.event_type == "document.processing_failed",
                )
            )
            == 1
        )


async def test_exhausted_retry_emits_processing_failed_event(
    queue_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    async with queue_factory() as session:
        document = await _make_document(
            session,
            storage,
            status=DocumentStatus.UPLOADED.value,
        )
        document_id = document.id

    provider = FakeProvider(failures=10)
    settings = Settings(
        app_env="test",
        job_max_attempts=2,
        job_retry_base_seconds=1,
        job_retry_max_seconds=1,
        job_lease_seconds=60,
        openai_api_key=None,
        openai_model=None,
    )
    registry = JobRegistry(
        {
            EXTRACT_INVOICE_JOB: build_extract_invoice_handler(
                settings,
                storage=storage,
                text_extractor=FakeTextExtractor(),
                extraction_provider=provider,
            )
        }
    )
    queue = JobQueue(
        queue_factory,
        settings,
        registry,
        worker_id="processing-test",
        on_terminal_failure=handle_extraction_terminal_failure,
    )
    job = await queue.enqueue(EXTRACT_INVOICE_JOB, {"document_id": str(document_id)})

    assert await queue.run_once() is True
    assert await queue.run_once(datetime.now(UTC) + timedelta(seconds=5)) is True

    async with queue_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        assert stored.status == JobStatus.FAILED.value
        events = (
            await session.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.aggregate_id == document_id,
                    OutboxEvent.event_type == "document.processing_failed",
                )
            )
        ).all()
        assert len(events) == 1
        assert events[0].payload_json["error_code"] == "provider_timeout"
