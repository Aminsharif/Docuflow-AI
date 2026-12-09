"""Health, readiness and version endpoints."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.readiness import check_database
from app.schemas.operations import HealthResponse, ReadyResponse, VersionResponse

router = APIRouter(tags=["operations"])


@router.get("/health", response_model=HealthResponse, summary="Process health")
async def health() -> HealthResponse:
    """Liveness probe: the process can serve requests."""
    return HealthResponse()


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse}},
    summary="Dependency readiness",
)
async def ready(request: Request) -> JSONResponse:
    """Readiness probe: required dependencies are reachable."""
    settings = request.app.state.settings
    engine = getattr(request.app.state, "engine", None)
    database_up = await check_database(engine)
    if not settings.database_url:
        database_state = "not_configured"
    else:
        database_state = "up" if database_up else "down"

    payload = ReadyResponse(
        status="ready" if database_up else "not_ready",
        checks={"database": database_state},
    )
    return JSONResponse(
        status_code=200 if database_up else 503,
        content=payload.model_dump(),
    )


@router.get("/version", response_model=VersionResponse, summary="Application version")
async def version(request: Request) -> VersionResponse:
    settings = request.app.state.settings
    return VersionResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
    )
