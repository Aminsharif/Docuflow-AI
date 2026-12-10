"""Document routes."""

from typing import Annotated, cast

from fastapi import APIRouter, File, Request, UploadFile, status

from app.api.deps import DbSession, OrgDocumentsUpload, StorageDep
from app.core.config import Settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.schemas.documents import DocumentResponse
from app.services.documents import DocumentService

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
