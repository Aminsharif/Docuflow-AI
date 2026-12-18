"""Document upload and read routes."""

import uuid
from datetime import date
from typing import Annotated, Literal, cast
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select

from app.api.deps import (
    CurrentAuth,
    DbSession,
    DocumentDelete,
    DocumentProcess,
    DocumentRead,
    OrgDocumentsRead,
    OrgDocumentsUpload,
    Pagination,
    StorageDep,
    pagination_params,
)
from app.core.config import Settings
from app.core.context import get_request_id
from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.domain.jobs import EXTRACT_INVOICE_JOB
from app.jobs.queue import JobQueue
from app.models import Document
from app.schemas.documents import (
    DocumentListResponse,
    DocumentResponse,
    DownloadUrlResponse,
)
from app.services.demo import DemoService, is_demo_organization
from app.services.documents import DocumentService
from app.services.rate_limit import RateLimiter
from app.services.retention import DocumentDeletionService
from app.storage.base import StorageError, StorageNotFound

router = APIRouter(tags=["documents"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


@router.post(
    "/organizations/{organization_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload an invoice document",
)
async def upload_document(
    request: Request,
    context: OrgDocumentsUpload,
    auth: CurrentAuth,
    session: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File(description="PDF, JPG or PNG invoice")],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    allow_duplicate: Annotated[bool, Query()] = False,
) -> DocumentResponse:
    await DemoService(session, _settings(request)).assert_upload_allowed(
        auth.session.id,
        context.organization,
    )
    limiter = RateLimiter(session, _settings(request))
    await limiter.check(
        "upload.user",
        f"{context.organization.id}:{context.user.id}",
        limit=_settings(request).upload_rate_limit_attempts,
        window_seconds=_settings(request).upload_rate_limit_window_seconds,
    )
    await limiter.check(
        "upload.organization",
        str(context.organization.id),
        limit=_settings(request).upload_org_quota_per_hour,
        window_seconds=3600,
    )

    service = DocumentService(
        session,
        _settings(request),
        storage,
        job_queue=cast(JobQueue | None, request.app.state.job_queue),
    )
    document = await service.upload(
        organization=context.organization,
        uploaded_by=context.user,
        upload=file,
        idempotency_key=idempotency_key,
        request_id=get_request_id(),
        allow_duplicate=allow_duplicate,
    )
    return DocumentResponse.model_validate(document)


@router.get(
    "/organizations/{organization_id}/documents",
    response_model=DocumentListResponse,
    summary="List organization documents",
)
async def list_documents(
    request: Request,
    context: OrgDocumentsRead,
    session: DbSession,
    storage: StorageDep,
    page: Annotated[Pagination, Depends(pagination_params)],
    status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(alias="q", max_length=200)] = None,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
) -> DocumentListResponse:
    rows, total = await DocumentService(session, _settings(request), storage).list_for_organization(
        context.organization.id,
        limit=page.limit,
        offset=page.offset,
        status=status_filter,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    return DocumentListResponse(
        items=[
            DocumentResponse.model_validate(
                {
                    "id": document.id,
                    "organization_id": document.organization_id,
                    "filename": document.filename,
                    "mime_type": document.mime_type,
                    "size_bytes": document.size_bytes,
                    "checksum": document.checksum,
                    "page_count": document.page_count,
                    "status": document.status,
                    "version": document.version,
                    "created_at": document.created_at,
                    "vendor_name": invoice.vendor_name if invoice else None,
                    "invoice_number": invoice.invoice_number if invoice else None,
                    "invoice_date": invoice.invoice_date if invoice else None,
                    "currency": invoice.currency if invoice else None,
                    "total": invoice.total if invoice else None,
                }
            )
            for document, invoice in rows
        ],
        total=total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Get a document",
)
async def get_document(context: DocumentRead) -> DocumentResponse:
    return DocumentResponse.model_validate(context.document)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_202_ACCEPTED,
    response_class=Response,
    summary="Request deletion of a document and its stored object",
)
async def delete_document(
    request: Request,
    context: DocumentDelete,
    session: DbSession,
    storage: StorageDep,
) -> Response:
    if is_demo_organization(context.organization):
        raise AppError(
            "demo_action_disabled",
            "Deleting demo fixtures is disabled.",
            status_code=403,
        )
    queue = cast(JobQueue | None, request.app.state.job_queue)
    if queue is None:
        raise AppError(
            "queue_unavailable",
            "The processing queue is not configured.",
            status_code=503,
        )
    await DocumentDeletionService(session, storage).request_deletion(
        context.document.id,
        organization_id=context.organization.id,
        actor=context.user,
        request_id=get_request_id(),
        reason="user",
        job_queue=queue,
    )
    return Response(status_code=status.HTTP_202_ACCEPTED)


async def _queue_for_processing(
    request: Request,
    document: Document,
    session: DbSession,
    *,
    allowed: set[DocumentStatus],
    scope: str,
    actor_id: uuid.UUID,
) -> DocumentResponse:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        scope,
        f"{document.organization_id}:{actor_id}",
        limit=settings.process_rate_limit_attempts,
        window_seconds=settings.process_rate_limit_window_seconds,
    )

    queue = cast(JobQueue | None, request.app.state.job_queue)
    if queue is None:
        raise AppError(
            "queue_unavailable",
            "The processing queue is not configured.",
            status_code=503,
        )

    try:
        locked = await session.scalar(
            select(Document)
            .where(Document.id == document.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if locked is None:
            raise AppError("not_found", "Document not found.", status_code=404)
        document = locked
        current = DocumentStatus(document.status)
        if current not in allowed:
            raise AppError(
                "invalid_transition",
                f"A document in state {current.value} cannot be queued for processing.",
                status_code=409,
            )
        ensure_transition(current, DocumentStatus.QUEUED)
    except InvalidDocumentTransition as exc:
        raise AppError("invalid_transition", str(exc), status_code=409) from exc

    document.status = DocumentStatus.QUEUED.value
    document.version += 1
    try:
        await queue.enqueue_in_session(
            session,
            EXTRACT_INVOICE_JOB,
            {"document_id": str(document.id)},
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    await session.refresh(document)
    return DocumentResponse.model_validate(document)


@router.post(
    "/documents/{document_id}/process",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue an uploaded document for processing",
)
async def process_document(
    request: Request,
    context: DocumentProcess,
    auth: CurrentAuth,
    session: DbSession,
) -> DocumentResponse:
    await DemoService(session, _settings(request)).assert_not_demo(
        auth.session.id,
        code="demo_processing_disabled",
        message="Live processing is disabled in the public demo.",
    )
    return await _queue_for_processing(
        request,
        context.document,
        session,
        allowed={DocumentStatus.UPLOADED},
        scope="document.process",
        actor_id=context.user.id,
    )


@router.post(
    "/documents/{document_id}/retry",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed document",
)
async def retry_document(
    request: Request,
    context: DocumentProcess,
    auth: CurrentAuth,
    session: DbSession,
) -> DocumentResponse:
    await DemoService(session, _settings(request)).assert_not_demo(
        auth.session.id,
        code="demo_processing_disabled",
        message="Live processing is disabled in the public demo.",
    )
    return await _queue_for_processing(
        request,
        context.document,
        session,
        allowed={DocumentStatus.FAILED},
        scope="document.process",
        actor_id=context.user.id,
    )


@router.post(
    "/documents/{document_id}/download-url",
    response_model=DownloadUrlResponse,
    summary="Create an authorized download URL",
)
async def create_download_url(
    request: Request,
    context: DocumentRead,
    storage: StorageDep,
) -> DownloadUrlResponse:
    settings = _settings(request)
    try:
        presigned = await storage.presigned_get_url(
            context.document.storage_key,
            expires_in=settings.presign_ttl_seconds,
        )
    except StorageError as exc:
        raise AppError(
            "storage_unavailable",
            "The document could not be prepared for download.",
            status_code=503,
        ) from exc

    if presigned is not None:
        return DownloadUrlResponse(
            url=presigned,
            mode="presigned",
            expires_in_seconds=settings.presign_ttl_seconds,
        )

    return DownloadUrlResponse(
        url=f"/api/v1/documents/{context.document.id}/content",
        mode="authenticated",
        expires_in_seconds=None,
    )


@router.get(
    "/documents/{document_id}/content",
    summary="Download document content through the API",
)
async def download_document_content(
    context: DocumentRead,
    storage: StorageDep,
    disposition: Annotated[Literal["attachment", "inline"], Query()] = "attachment",
) -> Response:
    try:
        data = await storage.get(context.document.storage_key)
    except StorageNotFound as exc:
        raise AppError("not_found", "Document content not found.", status_code=404) from exc
    except StorageError as exc:
        raise AppError(
            "storage_unavailable",
            "The document could not be downloaded.",
            status_code=503,
        ) from exc

    encoded_filename = quote(context.document.filename, safe="")
    headers = {
        "Content-Disposition": (
            f"{disposition}; filename=\"download\"; filename*=UTF-8''{encoded_filename}"
        ),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": (
            "frame-ancestors 'self'" if disposition == "inline" else "default-src 'none'; sandbox"
        ),
    }
    return Response(
        content=data,
        media_type=context.document.mime_type,
        headers=headers,
    )
