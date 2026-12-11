"""Workflow execution history and retry routes."""

import uuid
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Query, Request, status

from app.api.deps import (
    CurrentAuth,
    DbSession,
    OrgIntegrationsManage,
    OrgIntegrationsRead,
)
from app.core.config import Settings
from app.core.context import get_request_id
from app.schemas.executions import (
    WorkflowExecutionListResponse,
    WorkflowExecutionResponse,
)
from app.services.demo import DemoService
from app.services.executions import ExecutionRecord, WorkflowExecutionService
from app.services.rate_limit import RateLimiter

router = APIRouter(tags=["workflow-executions"])

ExecutionStatus = Literal[
    "pending",
    "dispatched",
    "running",
    "succeeded",
    "failed",
    "timed_out",
    "retry_scheduled",
]


def _response(record: ExecutionRecord) -> WorkflowExecutionResponse:
    execution = record.execution
    return WorkflowExecutionResponse(
        id=execution.id,
        organization_id=execution.organization_id,
        outbox_event_id=execution.outbox_event_id,
        event_type=record.event.event_type,
        document_id=record.event.aggregate_id,
        integration_id=execution.integration_id,
        integration_name=record.integration.name if record.integration else None,
        external_execution_id=execution.external_execution_id,
        status=execution.status,
        attempt=execution.attempt,
        response_summary=execution.response_summary,
        started_at=execution.started_at,
        finished_at=execution.finished_at,
        created_at=execution.created_at,
        updated_at=execution.updated_at,
    )


@router.get(
    "/organizations/{organization_id}/automation/executions",
    response_model=WorkflowExecutionListResponse,
    summary="List workflow executions",
)
async def list_executions(
    context: OrgIntegrationsRead,
    session: DbSession,
    status_filter: Annotated[ExecutionStatus | None, Query(alias="status")] = None,
    integration_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkflowExecutionListResponse:
    records, total = await WorkflowExecutionService(session).list_for_organization(
        context.organization.id,
        status=status_filter,
        integration_id=integration_id,
        limit=limit,
        offset=offset,
    )
    return WorkflowExecutionListResponse(
        items=[_response(record) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/organizations/{organization_id}/automation/executions/{execution_id}",
    response_model=WorkflowExecutionResponse,
    summary="Get a workflow execution",
)
async def get_execution(
    context: OrgIntegrationsRead,
    session: DbSession,
    execution_id: uuid.UUID,
) -> WorkflowExecutionResponse:
    record = await WorkflowExecutionService(session).get(
        context.organization.id,
        execution_id,
    )
    return _response(record)


@router.post(
    "/organizations/{organization_id}/automation/executions/{execution_id}/retry",
    response_model=WorkflowExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed workflow execution",
)
async def retry_execution(
    request: Request,
    context: OrgIntegrationsManage,
    auth: CurrentAuth,
    session: DbSession,
    execution_id: uuid.UUID,
) -> WorkflowExecutionResponse:
    settings = cast(Settings, request.app.state.settings)
    await DemoService(session, settings).assert_not_demo(
        auth.session.id,
        code="demo_automation_disabled",
        message="Automation retries are disabled in the public demo.",
    )
    await RateLimiter(session, settings).check(
        "execution.retry",
        f"{context.organization.id}:{context.user.id}",
        limit=settings.execution_retry_rate_limit_attempts,
        window_seconds=settings.execution_retry_rate_limit_window_seconds,
    )
    record = await WorkflowExecutionService(session).retry(
        context.organization.id,
        execution_id,
        actor=context.user,
        request_id=get_request_id(),
    )
    return _response(record)
