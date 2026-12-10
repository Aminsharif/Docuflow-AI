"""Submit, approve and reject routes."""

from typing import Annotated

from fastapi import APIRouter, Header

from app.api.deps import DbSession, DocumentDecide, DocumentSubmit
from app.core.context import get_request_id
from app.schemas.documents import DocumentResponse
from app.schemas.reviews import DecisionRequest, DocumentTransitionRequest
from app.services.reviews import DocumentReviewService

router = APIRouter(tags=["reviews"])

IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


@router.post(
    "/documents/{document_id}/submit-for-approval",
    response_model=DocumentResponse,
    summary="Submit a reviewed document for approval",
)
async def submit_for_approval(
    context: DocumentSubmit,
    session: DbSession,
    payload: DocumentTransitionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    return await DocumentReviewService(session).submit_for_approval(
        context.document.id,
        actor=context.user,
        organization_id=context.organization.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
        idempotency_key=idempotency_key,
        request_id=get_request_id(),
    )


@router.post(
    "/documents/{document_id}/approve",
    response_model=DocumentResponse,
    summary="Approve a pending document",
)
async def approve_document(
    context: DocumentDecide,
    session: DbSession,
    payload: DecisionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    return await DocumentReviewService(session).approve(
        context.document.id,
        actor=context.user,
        organization_id=context.organization.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
        comment=payload.comment,
        idempotency_key=idempotency_key,
        request_id=get_request_id(),
    )


@router.post(
    "/documents/{document_id}/reject",
    response_model=DocumentResponse,
    summary="Reject a document under review or pending approval",
)
async def reject_document(
    context: DocumentDecide,
    session: DbSession,
    payload: DecisionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    return await DocumentReviewService(session).reject(
        context.document.id,
        actor=context.user,
        organization_id=context.organization.id,
        actor_role=context.membership.role,
        expected_version=payload.version,
        comment=payload.comment,
        idempotency_key=idempotency_key,
        request_id=get_request_id(),
    )
