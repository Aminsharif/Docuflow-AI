"""FastAPI application factory and ASGI entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    Tests pass explicit settings; production uses environment variables through
    the cached ``get_settings()``.
    """
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging(resolved)
        logger.info(
            "api_started",
            extra={"environment": resolved.app_env, "version": resolved.app_version},
        )
        yield
        logger.info("api_stopped")

    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        docs_url=None if resolved.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if resolved.is_production else "/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
