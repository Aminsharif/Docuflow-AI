"""Shared FastAPI dependencies: CSRF and authenticated user resolution."""

import secrets
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db_session
from app.models import User
from app.services.auth import AuthenticatedUser, AuthService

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
