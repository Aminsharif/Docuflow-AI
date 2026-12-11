"""Submit, approve and reject routes."""

from typing import Annotated, cast

from fastapi import APIRouter, Header, Request

from app.api.deps import CurrentAuth, DbSession, DocumentContext, DocumentDecide, DocumentSubmit
from app.core.config import Settings
from app.core.context import get_request_id
from app.schemas.documents import DocumentResponse
from app.schemas.reviews import DecisionRequest, DocumentTransitionRequest
from app.services.demo import DemoService
from app.services.rate_limit import RateLimiter
from app.services.reviews import DocumentReviewService

router = APIRouter(tags=["reviews"])

IdempotencyHeader = Annotated[str | None, Header(alias="Idempotency-Key")]


async def _enforce_limit(
    request: Request,
    context: DocumentContext,
    auth: CurrentAuth,
    session: DbSession,
    *,
    action: str,
) -> None:
    settings = cast(Settings, request.app.state.settings)
    await DemoService(session, settings).consume(auth.session.id, action)
    await RateLimiter(session, settings).check(
        "review.action",
        f"{context.organization.id}:{context.user.id}",
        limit=settings.review_rate_limit_attempts,
        window_seconds=settings.review_rate_limit_window_seconds,
    )


@router.post(
    "/documents/{document_id}/submit-for-approval",
    response_model=DocumentResponse,
    summary="Submit a reviewed document for approval",
)
async def submit_for_approval(
    request: Request,
    context: DocumentSubmit,
    auth: CurrentAuth,
    session: DbSession,
    payload: DocumentTransitionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    await _enforce_limit(request, context, auth, session, action="review")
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
    request: Request,
    context: DocumentDecide,
    auth: CurrentAuth,
    session: DbSession,
    payload: DecisionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    await _enforce_limit(request, context, auth, session, action="approval")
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
    request: Request,
    context: DocumentDecide,
    auth: CurrentAuth,
    session: DbSession,
    payload: DecisionRequest,
    idempotency_key: IdempotencyHeader = None,
) -> DocumentResponse:
    await _enforce_limit(request, context, auth, session, action="approval")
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
