"""Async engine, session factory, and FastAPI dependency."""

from collections.abc import AsyncIterator
from typing import cast

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.errors import AppError


def create_engine(settings: Settings) -> AsyncEngine | None:
    """Create the engine without connecting. Returns None when unconfigured."""
    if not settings.database_url:
        return None
    return create_async_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={"server_settings": {"timezone": "UTC"}},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a session bound to the application's configured factory."""
    factory = cast(
        "async_sessionmaker[AsyncSession] | None",
        getattr(request.app.state, "session_factory", None),
    )
    if factory is None:
        raise AppError(
            "database_unavailable",
            "Database is not configured.",
            status_code=503,
        )
    async with factory() as session:
        yield session
