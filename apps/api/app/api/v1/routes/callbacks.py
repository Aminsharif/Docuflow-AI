"""Public, HMAC-authenticated n8n callback route (no browser session/CSRF)."""

from typing import cast

from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.core.config import Settings
from app.schemas.callbacks import WorkflowCallbackResponse
from app.services.callbacks import WorkflowCallbackService

router = APIRouter(tags=["automation-callbacks"])


@router.post(
    "/automation/callbacks/n8n",
    response_model=WorkflowCallbackResponse,
    summary="Receive an authenticated n8n workflow callback",
)
async def n8n_callback(
    request: Request,
    session: DbSession,
) -> WorkflowCallbackResponse:
    settings = cast(Settings, request.app.state.settings)
    raw_body = await request.body()
    execution = await WorkflowCallbackService(session, settings).handle(
        raw_body,
        timestamp=request.headers.get("X-DocuFlow-Callback-Timestamp"),
        signature=request.headers.get("X-DocuFlow-Callback-Signature"),
    )
    return WorkflowCallbackResponse(
        execution_id=execution.id,
        status=execution.status,
    )
