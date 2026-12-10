"""Safe, structured error responses.

Unhandled exceptions never expose stack traces, database errors or provider
messages to the client; they are logged server-side with a request ID.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.context import get_request_id

logger = logging.getLogger(__name__)

_HTTP_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
}


class AppError(Exception):
    """Expected application error with a stable machine-readable code."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    if isinstance(value, str):
        return value
    return get_request_id()


def _error_response(
    status_code: int,
    *,
    code: str,
    message: str,
    request_id: str | None,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    content = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id,
        }
    }
    response_headers = dict(headers or {})
    if request_id:
        response_headers["X-Request-ID"] = request_id
    return JSONResponse(status_code=status_code, content=content, headers=response_headers or None)


async def _handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):
        return await _handle_unexpected(request, exc)
    return _error_response(
        exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
        request_id=_request_id(request),
        headers=exc.headers,
    )


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    details: list[dict[str, Any]] = []
    if isinstance(exc, RequestValidationError):
        # FastAPI includes the raw input value in each error; never echo it back
        # because it may contain passwords, tokens or document content.
        for error in exc.errors()[:20]:
            details.append(
                {
                    "loc": list(error.get("loc", ())),
                    "msg": str(error.get("msg", "Invalid value")),
                    "type": str(error.get("type", "value_error")),
                }
            )
    return _error_response(
        422,
        code="validation_error",
        message="Request validation failed.",
        details=details,
        request_id=_request_id(request),
    )


async def _handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):
        return await _handle_unexpected(request, exc)

    status_code = exc.status_code
    message = exc.detail if isinstance(exc.detail, str) else "Request failed."
    if status_code >= 500:
        # Do not leak internal HTTP exception details.
        message = "An unexpected error occurred."
    return _error_response(
        status_code,
        code=_HTTP_CODES.get(status_code, "http_error"),
        message=message,
        request_id=_request_id(request),
    )


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    request_id = _request_id(request)
    logger.error(
        "unhandled_exception",
        exc_info=exc,
        extra={
            "request_id": request_id,
            "error_code": "internal_error",
            "exception_type": type(exc).__name__,
        },
    )
    return _error_response(
        500,
        code="internal_error",
        message="An unexpected error occurred.",
        request_id=request_id,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected)
