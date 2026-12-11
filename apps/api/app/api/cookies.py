"""Browser cookie helpers shared by login and demo sessions."""

from typing import Any, Literal

from fastapi import Response

from app.core.config import Settings

SameSite = Literal["lax", "strict", "none"]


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


def set_session_cookie(
    response: Response,
    token: str,
    settings: Settings,
    *,
    max_age_seconds: int | None = None,
) -> None:
    kwargs = _session_cookie_kwargs(settings)
    if max_age_seconds is not None:
        kwargs["max_age"] = max_age_seconds
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        **kwargs,
    )


def set_csrf_cookie(
    response: Response,
    token: str,
    settings: Settings,
    *,
    max_age_seconds: int | None = None,
) -> None:
    kwargs = _csrf_cookie_kwargs(settings)
    if max_age_seconds is not None:
        kwargs["max_age"] = max_age_seconds
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=token,
        **kwargs,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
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
