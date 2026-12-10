"""Submit, approve and reject routes."""

from fastapi import APIRouter

from app.api.deps import DbSession, DocumentDecide, DocumentSubmit
from app.schemas.documents import DocumentResponse
from app.schemas.reviews import DocumentTransitionRequest
from app.services.reviews import DocumentReviewService

router = APIRouter(tags=["reviews"])


@router.post(
    "/documents/{document_id}/submit-for-approval",
    response_model=DocumentResponse,
    summary="Submit a reviewed document for approval",
)
async def submit_for_approval(
    context: DocumentSubmit,
    session: DbSession,
    payload: DocumentTransitionRequest,
) -> DocumentResponse:
    document = await DocumentReviewService(session).submit_for_approval(
        context.document.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
    )
    return DocumentResponse.model_validate(document)


@router.post(
    "/documents/{document_id}/approve",
    response_model=DocumentResponse,
    summary="Approve a pending document",
)
async def approve_document(
    context: DocumentDecide,
    session: DbSession,
    payload: DocumentTransitionRequest,
) -> DocumentResponse:
    document = await DocumentReviewService(session).approve(
        context.document.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
    )
    return DocumentResponse.model_validate(document)


@router.post(
    "/documents/{document_id}/reject",
    response_model=DocumentResponse,
    summary="Reject a document under review or pending approval",
)
async def reject_document(
    context: DocumentDecide,
    session: DbSession,
    payload: DocumentTransitionRequest,
) -> DocumentResponse:
    document = await DocumentReviewService(session).reject(
        context.document.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
    )
    return DocumentResponse.model_validate(document)
