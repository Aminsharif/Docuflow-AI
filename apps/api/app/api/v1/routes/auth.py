"""Authentication routes: registration, login, logout, CSRF bootstrap."""

import logging
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.cookies import clear_auth_cookies, set_csrf_cookie, set_session_cookie
from app.api.deps import DbSession, get_current_auth
from app.core.config import Settings
from app.core.security import (
    generate_csrf_token,
    hash_client_ip,
)
from app.email import EmailSender
from app.schemas.auth import (
    CsrfResponse,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResetPasswordRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.services.auth import AuthenticatedUser, AuthService
from app.services.rate_limit import RateLimiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _email_sender(request: Request) -> EmailSender:
    return cast(EmailSender, request.app.state.email_sender)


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

    service = AuthService(
        session,
        settings,
        email_sender=_email_sender(request),
    )
    user = await service.register(
        email=str(payload.email),
        password=payload.password,
        display_name=payload.display_name,
    )
    try:
        await service.send_verification_email(user)
    except Exception:
        logger.exception("verification_email_failed", extra={"user_id": str(user.id)})
    ip = _client_ip(request)
    token, _ = await service.start_session(
        user,
        user_agent=_user_agent(request),
        ip_hash=hash_client_ip(ip, settings.app_secret_key),
    )

    set_session_cookie(response, token, settings)
    set_csrf_cookie(response, generate_csrf_token(), settings)
    return UserResponse.model_validate(user)


@router.post(
    "/verify-email",
    response_model=UserResponse,
    summary="Verify an email address",
)
async def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    session: DbSession,
) -> UserResponse:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        "auth.verify_email",
        _client_ip(request),
        limit=30,
        window_seconds=3600,
    )
    service = AuthService(
        session,
        settings,
        email_sender=_email_sender(request),
    )
    user = await service.verify_email(payload.token)
    return UserResponse.model_validate(user)


@router.post(
    "/verify-email/resend",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    summary="Resend the verification email",
)
async def resend_verification(
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(get_current_auth)],
    session: DbSession,
) -> MessageResponse:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        "auth.verify_email.resend",
        str(auth.user.id),
        limit=settings.password_reset_rate_limit_attempts,
        window_seconds=settings.password_reset_rate_limit_window_seconds,
    )
    service = AuthService(
        session,
        settings,
        email_sender=_email_sender(request),
    )
    try:
        await service.send_verification_email(auth.user)
    except Exception:
        logger.exception(
            "verification_email_failed",
            extra={"user_id": str(auth.user.id)},
        )
    return MessageResponse(message="If verification is still required, an email was sent.")


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=MessageResponse,
    summary="Request a password reset link",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: DbSession,
) -> MessageResponse:
    settings = _settings(request)
    normalized_email = str(payload.email).strip().lower()
    await RateLimiter(session, settings).check(
        "auth.forgot_password",
        f"{_client_ip(request)}:{normalized_email}",
        limit=settings.password_reset_rate_limit_attempts,
        window_seconds=settings.password_reset_rate_limit_window_seconds,
    )
    service = AuthService(
        session,
        settings,
        email_sender=_email_sender(request),
    )
    try:
        await service.request_password_reset(normalized_email)
    except Exception:
        logger.exception("password_reset_email_failed")
    return MessageResponse(message="If an account exists for that email, a reset link was sent.")


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Choose a new password with a reset token",
)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: DbSession,
) -> Response:
    settings = _settings(request)
    await RateLimiter(session, settings).check(
        "auth.reset_password",
        _client_ip(request),
        limit=settings.password_reset_rate_limit_attempts,
        window_seconds=settings.password_reset_rate_limit_window_seconds,
    )
    service = AuthService(
        session,
        settings,
        email_sender=_email_sender(request),
    )
    await service.reset_password(payload.token, payload.new_password)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response, settings)
    return response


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
