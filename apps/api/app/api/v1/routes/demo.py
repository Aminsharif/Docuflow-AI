"""Public demo session entry and status routes."""

from typing import cast

from fastapi import APIRouter, Request, Response, status

from app.api.cookies import set_csrf_cookie, set_session_cookie
from app.api.deps import CurrentAuth, DbSession, StorageDep
from app.core.config import Settings
from app.core.security import generate_csrf_token, hash_client_ip
from app.schemas.demo import SANDBOX_NOTICE, DemoQuotaInfo, DemoSessionResponse
from app.services.demo import DemoService, DemoSessionInfo
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/demo", tags=["demo"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _response(info: DemoSessionInfo) -> DemoSessionResponse:
    return DemoSessionResponse(
        id=info.session.id,
        organization_id=info.organization.id,
        user_id=info.user.id,
        expires_at=info.session.expires_at,
        remaining_seconds=info.remaining_seconds,
        quotas=DemoQuotaInfo(limits=info.limits, usage=info.usage),
        sandbox_notice=SANDBOX_NOTICE,
    )


@router.post(
    "/sessions",
    response_model=DemoSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start an isolated public demo session",
)
async def start_demo_session(
    request: Request,
    response: Response,
    session: DbSession,
    storage: StorageDep,
) -> DemoSessionResponse:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        "demo.create",
        _client_ip(request),
        limit=settings.demo_session_rate_limit_attempts,
        window_seconds=settings.demo_session_rate_limit_window_seconds,
    )

    token, info = await DemoService(session, settings, storage).start(
        user_agent=request.headers.get("user-agent", "")[:512] or None,
        ip_hash=hash_client_ip(_client_ip(request), settings.app_secret_key),
    )
    max_age = max(1, info.remaining_seconds)
    set_session_cookie(response, token, settings, max_age_seconds=max_age)
    set_csrf_cookie(response, generate_csrf_token(), settings, max_age_seconds=max_age)
    return _response(info)


@router.get(
    "/session",
    response_model=DemoSessionResponse,
    summary="Read the active demo session",
)
async def get_demo_session(
    request: Request,
    auth: CurrentAuth,
    session: DbSession,
) -> DemoSessionResponse:
    info = await DemoService(session, _settings(request)).require_active(auth.session.id)
    return _response(info)
