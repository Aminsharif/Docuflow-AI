"""Workflow execution history and manual retry."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.outbox import OUTBOX_PENDING
from app.models import AuditLog, Integration, OutboxEvent, User, WorkflowExecution

_RETRYABLE_EXECUTION_STATUSES = frozenset({"failed", "timed_out"})


@dataclass(frozen=True)
class ExecutionRecord:
    execution: WorkflowExecution
    event: OutboxEvent
    integration: Integration | None


class WorkflowExecutionService:
    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def list_for_organization(
        self,
        organization_id: uuid.UUID,
        *,
        status: str | None = None,
        integration_id: uuid.UUID | None = None,
        limit: int,
        offset: int,
    ) -> tuple[list[ExecutionRecord], int]:
        conditions = [WorkflowExecution.organization_id == organization_id]
        if status is not None:
            conditions.append(WorkflowExecution.status == status)
        if integration_id is not None:
            conditions.append(WorkflowExecution.integration_id == integration_id)

        total = int(
            await self._db.scalar(
                select(func.count()).select_from(WorkflowExecution).where(*conditions)
            )
            or 0
        )
        rows = (
            await self._db.execute(
                select(WorkflowExecution, OutboxEvent, Integration)
                .join(OutboxEvent, OutboxEvent.id == WorkflowExecution.outbox_event_id)
                .outerjoin(Integration, Integration.id == WorkflowExecution.integration_id)
                .where(*conditions)
                .order_by(WorkflowExecution.created_at.desc(), WorkflowExecution.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
        return [
            ExecutionRecord(execution=execution, event=event, integration=integration)
            for execution, event, integration in rows
        ], total

    async def get(
        self,
        organization_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> ExecutionRecord:
        row = (
            await self._db.execute(
                select(WorkflowExecution, OutboxEvent, Integration)
                .join(OutboxEvent, OutboxEvent.id == WorkflowExecution.outbox_event_id)
                .outerjoin(Integration, Integration.id == WorkflowExecution.integration_id)
                .where(
                    WorkflowExecution.id == execution_id,
                    WorkflowExecution.organization_id == organization_id,
                )
            )
        ).one_or_none()
        if row is None:
            raise _not_found()
        execution, event, integration = row
        return ExecutionRecord(execution=execution, event=event, integration=integration)

    async def retry(
        self,
        organization_id: uuid.UUID,
        execution_id: uuid.UUID,
        *,
        actor: User,
        request_id: str | None = None,
    ) -> ExecutionRecord:
        execution = await self._db.scalar(
            select(WorkflowExecution)
            .where(
                WorkflowExecution.id == execution_id,
                WorkflowExecution.organization_id == organization_id,
            )
            .with_for_update()
        )
        if execution is None:
            raise _not_found()
        if execution.status not in _RETRYABLE_EXECUTION_STATUSES:
            raise AppError(
                "invalid_state",
                "Only failed or timed-out executions can be retried.",
                status_code=409,
                details={"status": execution.status},
            )

        event = await self._db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == execution.outbox_event_id).with_for_update()
        )
        if event is None:
            raise _not_found()

        previous_status = execution.status
        now = datetime.now(UTC)
        event.status = OUTBOX_PENDING
        event.attempts = 0
        event.available_at = now
        event.locked_at = None
        event.locked_by = None
        event.last_error = None
        execution.status = "retry_scheduled"
        execution.finished_at = None
        execution.external_execution_id = None
        self._db.add(
            AuditLog(
                organization_id=organization_id,
                actor_type="user",
                actor_id=actor.id,
                action="workflow.retry_requested",
                resource_type="workflow_execution",
                resource_id=execution.id,
                metadata_json={
                    "previous_status": previous_status,
                    "outbox_event_id": str(event.id),
                    "attempt": execution.attempt,
                },
                request_id=request_id,
            )
        )
        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        await self._db.refresh(execution)
        return await self.get(organization_id, execution_id)


def _not_found() -> AppError:
    return AppError("not_found", "Workflow execution not found.", status_code=404)
