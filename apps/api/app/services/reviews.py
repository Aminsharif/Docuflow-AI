"""Review workflow actions with backend-enforced roles and transitions."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.domain.roles import Permission, has_permission
from app.models import Document


class DocumentReviewService:
    """Submit, approve or reject a document.

    Permission checks live here as well as in the HTTP dependencies so direct
    service calls cannot bypass the workflow.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def submit_for_approval(
        self,
        document_id: uuid.UUID,
        *,
        actor_role: str,
        expected_version: int,
    ) -> Document:
        return await self._apply(
            document_id,
            target=DocumentStatus.PENDING_APPROVAL,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_SUBMIT,
            expected_version=expected_version,
        )

    async def approve(
        self,
        document_id: uuid.UUID,
        *,
        actor_role: str,
        expected_version: int,
    ) -> Document:
        return await self._apply(
            document_id,
            target=DocumentStatus.APPROVED,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_DECIDE,
            expected_version=expected_version,
        )

    async def reject(
        self,
        document_id: uuid.UUID,
        *,
        actor_role: str,
        expected_version: int,
    ) -> Document:
        return await self._apply(
            document_id,
            target=DocumentStatus.REJECTED,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_DECIDE,
            expected_version=expected_version,
        )

    async def _apply(
        self,
        document_id: uuid.UUID,
        *,
        target: DocumentStatus,
        actor_role: str,
        permission: Permission,
        expected_version: int,
    ) -> Document:
        if not has_permission(actor_role, permission):
            raise AppError(
                "forbidden",
                "You do not have permission to perform this action.",
                status_code=403,
            )

        document = await self._db.scalar(
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if document is None:
            raise AppError("not_found", "Document not found.", status_code=404)

        if document.version != expected_version:
            raise AppError(
                "version_conflict",
                "The document was changed by someone else. Reload and try again.",
                status_code=409,
                details={
                    "current_version": document.version,
                    "provided_version": expected_version,
                },
            )

        try:
            ensure_transition(document.status, target)
        except InvalidDocumentTransition as exc:
            raise AppError(
                "invalid_transition",
                str(exc),
                status_code=409,
                details={
                    "current_status": document.status,
                    "target_status": target.value,
                },
            ) from exc

        document.status = target.value
        document.version += 1
        try:
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise
        await self._db.refresh(document)
        return document
