"""Shared FastAPI dependencies: CSRF, authenticated user, organization RBAC."""

import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.domain.documents import DocumentStatus
from app.domain.roles import Permission, has_permission
from app.models import Document, Organization, OrganizationMember, User
from app.repositories.documents import DocumentRepository
from app.repositories.memberships import MembershipRepository
from app.repositories.organizations import OrganizationRepository
from app.services.auth import AuthenticatedUser, AuthService
from app.storage.base import ObjectStorage

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

DbSession = Annotated[AsyncSession, Depends(get_db_session)]


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


async def require_csrf(request: Request) -> None:
    """Double-submit CSRF validation for every unsafe API request."""
    if request.method in SAFE_METHODS:
        return

    settings = _settings(request)
    cookie_token = request.cookies.get(settings.csrf_cookie_name)
    header_token = request.headers.get("x-csrf-token")

    if (
        not cookie_token
        or not header_token
        or not secrets.compare_digest(cookie_token, header_token)
    ):
        raise AppError(
            "csrf_failed",
            "Missing or invalid CSRF token.",
            status_code=403,
        )


async def get_current_auth(
    request: Request,
    session: DbSession,
) -> AuthenticatedUser:
    settings = _settings(request)
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AppError(
            "unauthenticated",
            "Authentication is required.",
            status_code=401,
        )

    service = AuthService(session, settings)
    return await service.resolve_session(token)


async def get_current_user(
    auth: Annotated[AuthenticatedUser, Depends(get_current_auth)],
) -> User:
    return auth.user


def get_storage(request: Request) -> ObjectStorage:
    return cast(ObjectStorage, request.app.state.storage)


StorageDep = Annotated[ObjectStorage, Depends(get_storage)]


CurrentAuth = Annotated[AuthenticatedUser, Depends(get_current_auth)]


class Pagination(BaseModel):
    limit: int
    offset: int


async def pagination_params(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Pagination:
    return Pagination(limit=limit, offset=offset)


@dataclass(frozen=True)
class OrganizationContext:
    organization: Organization
    membership: OrganizationMember
    user: User


def _organization_not_found() -> AppError:
    return AppError("not_found", "Organization not found.", status_code=404)


async def build_org_context(
    session: AsyncSession,
    organization_id: uuid.UUID,
    user: User,
) -> OrganizationContext:
    membership = await MembershipRepository(session).get_active(organization_id, user.id)
    if membership is None:
        raise _organization_not_found()

    organization = await OrganizationRepository(session).get_by_id(organization_id)
    if organization is None:
        raise _organization_not_found()

    return OrganizationContext(
        organization=organization,
        membership=membership,
        user=user,
    )


async def get_org_context(
    organization_id: uuid.UUID,
    auth: CurrentAuth,
    session: DbSession,
) -> OrganizationContext:
    return await build_org_context(session, organization_id, auth.user)


def require_org_permission(
    permission: Permission,
) -> Callable[..., Awaitable[OrganizationContext]]:
    async def _dependency(
        context: Annotated[OrganizationContext, Depends(get_org_context)],
    ) -> OrganizationContext:
        if not has_permission(context.membership.role, permission):
            raise AppError(
                "forbidden",
                "You do not have permission to perform this action.",
                status_code=403,
            )
        return context

    return _dependency


OrgRead = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.ORGANIZATION_READ)),
]
OrgManage = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.ORGANIZATION_MANAGE)),
]
OrgMembersRead = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.MEMBERS_READ)),
]
OrgDocumentsUpload = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.DOCUMENTS_UPLOAD)),
]
OrgDocumentsRead = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.DOCUMENTS_READ)),
]
OrgDecide = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.DOCUMENTS_DECIDE)),
]
OrgAuditRead = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.AUDIT_READ)),
]
OrgIntegrationsRead = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.INTEGRATIONS_READ)),
]
OrgIntegrationsManage = Annotated[
    OrganizationContext,
    Depends(require_org_permission(Permission.INTEGRATIONS_MANAGE)),
]


@dataclass(frozen=True)
class DocumentContext:
    document: Document
    organization: Organization
    membership: OrganizationMember
    user: User


def _document_not_found() -> AppError:
    return AppError("not_found", "Document not found.", status_code=404)


async def get_document_context(
    document_id: uuid.UUID,
    auth: CurrentAuth,
    session: DbSession,
) -> DocumentContext:
    document = await DocumentRepository(session).get_by_id(document_id)
    if document is None or document.status == DocumentStatus.DELETING.value:
        raise _document_not_found()

    try:
        organization_context = await build_org_context(
            session,
            document.organization_id,
            auth.user,
        )
    except AppError as exc:
        if exc.status_code == 404:
            raise _document_not_found() from None
        raise

    return DocumentContext(
        document=document,
        organization=organization_context.organization,
        membership=organization_context.membership,
        user=auth.user,
    )


def require_document_permission(
    permission: Permission,
) -> Callable[..., Awaitable[DocumentContext]]:
    async def _dependency(
        context: Annotated[DocumentContext, Depends(get_document_context)],
    ) -> DocumentContext:
        if not has_permission(context.membership.role, permission):
            raise AppError(
                "forbidden",
                "You do not have permission to perform this action.",
                status_code=403,
            )
        return context

    return _dependency


DocumentRead = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_READ)),
]
DocumentEdit = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_EDIT)),
]
DocumentSubmit = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_SUBMIT)),
]
DocumentDecide = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_DECIDE)),
]
DocumentProcess = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_PROCESS)),
]
DocumentDelete = Annotated[
    DocumentContext,
    Depends(require_document_permission(Permission.DOCUMENTS_DELETE)),
]
