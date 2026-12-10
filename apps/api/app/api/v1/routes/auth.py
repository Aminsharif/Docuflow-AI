"""Authentication routes: registration, login, logout, CSRF bootstrap."""

from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Request, Response, status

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

SameSite = Literal["lax", "strict", "none"]


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _user_agent(request: Request) -> str | None:
    value = request.headers.get("user-agent")
    return value[:512] if value else None


def _session_cookie_kwargs(settings: Settings) -> dict[str, Any]:
    samesite: SameSite = "lax"
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": samesite,
        "path": "/",
        "max_age": settings.session_ttl_minutes * 60,
    }


def _csrf_cookie_kwargs(settings: Settings) -> dict[str, Any]:
    samesite: SameSite = "lax"
    return {
        "httponly": False,
        "secure": settings.cookie_secure,
        "samesite": samesite,
        "path": "/",
        "max_age": settings.session_ttl_minutes * 60,
    }


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        **_session_cookie_kwargs(settings),
    )


def _set_csrf_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        **_csrf_cookie_kwargs(settings),
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )


@router.get("/csrf", response_model=CsrfResponse, summary="Issue a CSRF token")
async def issue_csrf(request: Request, response: Response) -> CsrfResponse:
    settings = _settings(request)
    existing = request.cookies.get(settings.csrf_cookie_name)
    token = existing if existing else generate_csrf_token()
    _set_csrf_cookie(response, token, settings)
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

    _set_session_cookie(response, token, settings)
    _set_csrf_cookie(response, generate_csrf_token(), settings)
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

    _set_session_cookie(response, token, settings)
    _set_csrf_cookie(response, generate_csrf_token(), settings)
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
    _clear_auth_cookies(response, settings)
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
    _clear_auth_cookies(response, settings)
    return response
