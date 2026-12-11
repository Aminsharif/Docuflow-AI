"""Authentication routes: registration, login, logout, CSRF bootstrap."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.cookies import clear_auth_cookies, set_csrf_cookie, set_session_cookie
from app.api.deps import DbSession, get_current_auth
from app.core.config import Settings
from app.core.security import (
    generate_csrf_token,
    hash_client_ip,
)
from app.schemas.auth import CsrfResponse, LoginRequest, RegisterRequest, UserResponse
from app.services.auth import AuthenticatedUser, AuthService
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/auth", tags=["auth"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _user_agent(request: Request) -> str | None:
    value = request.headers.get("user-agent")
    return value[:512] if value else None


@router.get("/csrf", response_model=CsrfResponse, summary="Issue a CSRF token")
async def issue_csrf(request: Request, response: Response) -> CsrfResponse:
    settings = _settings(request)
    existing = request.cookies.get(settings.csrf_cookie_name)
    token = existing if existing else generate_csrf_token()
    set_csrf_cookie(response, token, settings)
    return CsrfResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an account",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> UserResponse:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        "auth.register",
        _client_ip(request),
        limit=settings.registration_rate_limit_attempts,
        window_seconds=settings.registration_rate_limit_window_seconds,
    )

    service = AuthService(session, settings)
    user = await service.register(
        email=str(payload.email),
        password=payload.password,
        display_name=payload.display_name,
    )
    ip = _client_ip(request)
    token, _ = await service.start_session(
        user,
        user_agent=_user_agent(request),
        ip_hash=hash_client_ip(ip, settings.app_secret_key),
    )

    set_session_cookie(response, token, settings)
    set_csrf_cookie(response, generate_csrf_token(), settings)
    return UserResponse.model_validate(user)


@router.post("/login", response_model=UserResponse, summary="Log in")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> UserResponse:
    settings = _settings(request)
    normalized_email = str(payload.email).strip().lower()
    await RateLimiter(session, settings).check(
        "auth.login",
        f"{_client_ip(request)}:{normalized_email}",
        limit=settings.login_rate_limit_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )

    service = AuthService(session, settings)
    user = await service.authenticate(
        email=normalized_email,
        password=payload.password,
    )
    ip = _client_ip(request)
    token, _ = await service.start_session(
        user,
        user_agent=_user_agent(request),
        ip_hash=hash_client_ip(ip, settings.app_secret_key),
    )

    set_session_cookie(response, token, settings)
    set_csrf_cookie(response, generate_csrf_token(), settings)
    return UserResponse.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Log out")
async def logout(
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(get_current_auth)],
    session: DbSession,
) -> Response:
    settings = _settings(request)
    await AuthService(session, settings).revoke_session(auth.session)

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Log out of every session",
)
async def logout_all(
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(get_current_auth)],
    session: DbSession,
) -> Response:
    settings = _settings(request)
    await AuthService(session, settings).revoke_all_sessions(auth.user.id)

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response
