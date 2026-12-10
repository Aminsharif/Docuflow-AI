"""Document upload and read routes."""

from typing import Annotated, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status

from app.api.deps import (
    DbSession,
    DocumentRead,
    OrgDocumentsRead,
    OrgDocumentsUpload,
    Pagination,
    StorageDep,
    pagination_params,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import SlidingWindowRateLimiter
from app.domain.documents import DocumentStatus
from app.schemas.documents import (
    DocumentListResponse,
    DocumentResponse,
    DownloadUrlResponse,
)
from app.services.documents import DocumentService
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
    session: DbSession,
    storage: StorageDep,
    file: Annotated[UploadFile, File(description="PDF, JPG or PNG invoice")],
) -> DocumentResponse:
    limiter = cast(SlidingWindowRateLimiter, request.app.state.upload_rate_limiter)
    limiter.check(f"upload:{context.organization.id}:{context.user.id}")

    service = DocumentService(session, _settings(request), storage)
    document = await service.upload(
        organization=context.organization,
        uploaded_by=context.user,
        upload=file,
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
) -> DocumentListResponse:
    items, total = await DocumentService(
        session, _settings(request), storage
    ).list_for_organization(
        context.organization.id,
        limit=page.limit,
        offset=page.offset,
        status=status_filter,
    )
    return DocumentListResponse(
        items=[DocumentResponse.model_validate(item) for item in items],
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
            f"attachment; filename=\"download\"; filename*=UTF-8''{encoded_filename}"
        ),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    return Response(
        content=data,
        media_type=context.document.mime_type,
        headers=headers,
    )
