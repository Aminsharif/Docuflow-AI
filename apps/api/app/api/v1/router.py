"""API v1 route registration.

Every route on this router is CSRF-protected for unsafe methods. Webhook and
callback routes that authenticate with HMAC must be mounted on a separate router
so they do not require browser cookies.
"""

from fastapi import APIRouter, Depends

from app.api.deps import require_csrf
from app.api.v1.routes import (
    approvals,
    audit,
    auth,
    dashboard,
    demo,
    documents,
    executions,
    extractions,
    integrations,
    invitations,
    invoices,
    operations,
    organizations,
    reviews,
    users,
    validations,
)

api_router = APIRouter(dependencies=[Depends(require_csrf)])
api_router.include_router(operations.router)
api_router.include_router(auth.router)
api_router.include_router(demo.router)
api_router.include_router(users.router)
api_router.include_router(organizations.router)
api_router.include_router(invitations.router)
api_router.include_router(dashboard.router)
api_router.include_router(documents.router)
api_router.include_router(validations.router)
api_router.include_router(invoices.router)
api_router.include_router(reviews.router)
api_router.include_router(extractions.router)
api_router.include_router(approvals.router)
api_router.include_router(audit.router)
api_router.include_router(integrations.router)
api_router.include_router(executions.router)
