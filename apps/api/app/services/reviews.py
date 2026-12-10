"""Review workflow actions with roles, decisions and idempotency."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.domain.documents import (
    DocumentStatus,
    InvalidDocumentTransition,
    ensure_transition,
)
from app.domain.roles import Permission, has_permission
from app.models import Approval, Document, IdempotencyKey, Invoice, User
from app.schemas.documents import DocumentResponse

IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_IDEMPOTENCY_KEY_LENGTH = 200

SUBMIT_OPERATION = "documents.submit_for_approval"
APPROVE_OPERATION = "documents.approve"
REJECT_OPERATION = "documents.reject"

_DECISION_TARGETS = frozenset({DocumentStatus.APPROVED, DocumentStatus.REJECTED})


class DocumentReviewService:
    """Submit, approve or reject a document.

    Permission checks live here as well as in the HTTP dependencies so direct
    service calls cannot bypass the workflow. Decisions store an immutable
    approval row with the invoice version at decision time.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._db = session

    async def submit_for_approval(
        self,
        document_id: uuid.UUID,
        *,
        actor: User,
        organization_id: uuid.UUID,
        actor_role: str,
        expected_version: int,
        idempotency_key: str | None = None,
    ) -> DocumentResponse:
        return await self._apply(
            document_id,
            target=DocumentStatus.PENDING_APPROVAL,
            actor=actor,
            organization_id=organization_id,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_SUBMIT,
            expected_version=expected_version,
            operation=SUBMIT_OPERATION,
            idempotency_key=idempotency_key,
            comment=None,
        )

    async def approve(
        self,
        document_id: uuid.UUID,
        *,
        actor: User,
        organization_id: uuid.UUID,
        actor_role: str,
        expected_version: int,
        comment: str | None = None,
        idempotency_key: str | None = None,
    ) -> DocumentResponse:
        return await self._apply(
            document_id,
            target=DocumentStatus.APPROVED,
            actor=actor,
            organization_id=organization_id,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_DECIDE,
            expected_version=expected_version,
            operation=APPROVE_OPERATION,
            idempotency_key=idempotency_key,
            comment=comment,
        )

    async def reject(
        self,
        document_id: uuid.UUID,
        *,
        actor: User,
        organization_id: uuid.UUID,
        actor_role: str,
        expected_version: int,
        comment: str | None = None,
        idempotency_key: str | None = None,
    ) -> DocumentResponse:
        return await self._apply(
            document_id,
            target=DocumentStatus.REJECTED,
            actor=actor,
            organization_id=organization_id,
            actor_role=actor_role,
            permission=Permission.DOCUMENTS_DECIDE,
            expected_version=expected_version,
            operation=REJECT_OPERATION,
            idempotency_key=idempotency_key,
            comment=comment,
        )

    async def _apply(
        self,
        document_id: uuid.UUID,
        *,
        target: DocumentStatus,
        actor: User,
        organization_id: uuid.UUID,
        actor_role: str,
        permission: Permission,
        expected_version: int,
        operation: str,
        idempotency_key: str | None,
        comment: str | None,
    ) -> DocumentResponse:
        if not has_permission(actor_role, permission):
            raise AppError(
                "forbidden",
                "You do not have permission to perform this action.",
                status_code=403,
            )

        key = _normalize_key(idempotency_key)
        if key is not None:
            replayed = await self._replay(organization_id, key, operation)
            if replayed is not None:
                return replayed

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

        invoice: Invoice | None = None
        if target in _DECISION_TARGETS:
            invoice = await self._db.scalar(
                select(Invoice)
                .where(Invoice.document_id == document_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if invoice is None:
                raise AppError(
                    "invoice_not_found",
                    "A decision requires an extracted invoice.",
                    status_code=409,
                )

        document.status = target.value
        document.version += 1
        if invoice is not None:
            self._db.add(
                Approval(
                    document_id=document.id,
                    invoice_version=invoice.version,
                    decision=target.value,
                    actor_user_id=actor.id,
                    comment=comment,
                )
            )

        response = DocumentResponse.model_validate(document)
        now = datetime.now(UTC)
        if key is not None:
            self._db.add(
                IdempotencyKey(
                    organization_id=organization_id,
                    key=key,
                    operation=operation,
                    response_reference=f"document:{document.id}",
                    response_json=response.model_dump(mode="json"),
                    expires_at=now + IDEMPOTENCY_TTL,
                )
            )

        try:
            await self._db.commit()
        except IntegrityError:
            await self._db.rollback()
            if key is not None:
                replayed = await self._replay(organization_id, key, operation)
                if replayed is not None:
                    return replayed
            raise
        await self._db.refresh(document)
        return response

    async def _replay(
        self,
        organization_id: uuid.UUID,
        key: str,
        operation: str,
    ) -> DocumentResponse | None:
        stored = await self._db.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.organization_id == organization_id,
                IdempotencyKey.key == key,
            )
        )
        if stored is None:
            return None

        if stored.operation != operation:
            raise AppError(
                "idempotency_conflict",
                "This idempotency key was already used for a different action.",
                status_code=409,
                details={"existing_operation": stored.operation},
            )

        if stored.expires_at <= datetime.now(UTC):
            await self._db.delete(stored)
            await self._db.flush()
            return None

        if stored.response_json is None:
            raise AppError(
                "idempotency_conflict",
                "This idempotency key has no replayable response.",
                status_code=409,
            )
        return DocumentResponse.model_validate(stored.response_json)


def _normalize_key(value: str | None) -> str | None:
    if value is None:
        return None
    key = value.strip()
    if not key:
        return None
    if len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise AppError(
            "invalid_idempotency_key",
            f"Idempotency-Key must be at most {MAX_IDEMPOTENCY_KEY_LENGTH} characters.",
            status_code=400,
        )
    return key
