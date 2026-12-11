"""Token-authenticated maintenance endpoints for scheduled n8n workflows."""

import secrets
from typing import cast

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel

from app.api.deps import DbSession, StorageDep
from app.core.config import Settings
from app.core.errors import AppError
from app.services.demo import DemoService

router = APIRouter(prefix="/automation/maintenance", tags=["maintenance"])


class DemoCleanupResponse(BaseModel):
    cleaned: int


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


@router.post(
    "/demo-cleanup",
    response_model=DemoCleanupResponse,
    summary="Expire demo sessions and delete their data",
)
async def cleanup_demo_sessions(
    request: Request,
    session: DbSession,
    storage: StorageDep,
    x_maintenance_token: str | None = Header(default=None, alias="X-Maintenance-Token"),
) -> DemoCleanupResponse:
    settings = _settings(request)
    if not settings.maintenance_token:
        raise AppError(
            "maintenance_disabled",
            "Maintenance authentication is not configured.",
            status_code=503,
        )
    if not x_maintenance_token or not secrets.compare_digest(
        x_maintenance_token,
        settings.maintenance_token,
    ):
        raise AppError(
            "unauthorized",
            "A valid maintenance token is required.",
            status_code=401,
        )
    cleaned = await DemoService(session, settings, storage).cleanup_expired()
    return DemoCleanupResponse(cleaned=cleaned)
