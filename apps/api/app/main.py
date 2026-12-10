"""FastAPI application factory and ASGI entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.api.v1.routes.callbacks import router as callbacks_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import create_engine, create_session_factory
from app.jobs.queue import JobQueue
from app.jobs.registry import JobRegistry
from app.storage.factory import create_storage

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application.

    Tests pass explicit settings; production uses environment variables through
    the cached ``get_settings()``.
    """
    resolved = settings or get_settings()
    engine = create_engine(resolved)
    session_factory = create_session_factory(engine) if engine is not None else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging(resolved)
        logger.info(
            "api_started",
            extra={"environment": resolved.app_env, "version": resolved.app_version},
        )
        yield
        if engine is not None:
            await engine.dispose()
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
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.storage = create_storage(resolved)
    app.state.job_queue = (
        JobQueue(session_factory, resolved, JobRegistry()) if session_factory is not None else None
    )
    app.state.login_rate_limiter = SlidingWindowRateLimiter(
        limit=resolved.login_rate_limit_attempts,
        window_seconds=resolved.login_rate_limit_window_seconds,
    )
    app.state.registration_rate_limiter = SlidingWindowRateLimiter(
        limit=resolved.registration_rate_limit_attempts,
        window_seconds=resolved.registration_rate_limit_window_seconds,
    )
    app.state.upload_rate_limiter = SlidingWindowRateLimiter(
        limit=resolved.upload_rate_limit_attempts,
        window_seconds=resolved.upload_rate_limit_window_seconds,
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(callbacks_router, prefix="/api/v1")
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()
