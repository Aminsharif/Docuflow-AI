"""Shared pytest fixtures."""

from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.main import create_app

_API_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        database_url=None,
        log_level="CRITICAL",
        email_provider="console",
    )


@pytest.fixture
def app(test_settings: Settings) -> FastAPI:
    return create_app(test_settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return url


@pytest.fixture(scope="session")
def alembic_config(test_database_url: str) -> Config:
    config = Config(str(_API_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(_API_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", test_database_url.replace("%", "%%"))
    return config


@pytest.fixture(scope="session")
def migrated_database(alembic_config: Config) -> None:
    command.upgrade(alembic_config, "head")


_AUTH_DEFAULTS: dict[str, object] = {
    "app_env": "test",
    "app_secret_key": "test-secret-key-for-tests-only",
    "cookie_secure": False,
    "log_level": "CRITICAL",
    "registration_rate_limit_attempts": 100,
    "email_provider": "console",
    # Integration tests explicitly enable rate limiting where they exercise it;
    # this avoids cross-test shared counters for unrelated request flows.
    "rate_limit_enabled": False,
}


@pytest.fixture
def auth_app_factory(
    test_database_url: str,
    migrated_database: None,
) -> Callable[..., FastAPI]:
    def _factory(**overrides: object) -> FastAPI:
        settings = Settings(
            database_url=test_database_url,
            test_database_url=test_database_url,
            **{**_AUTH_DEFAULTS, **overrides},  # type: ignore[arg-type]
        )
        return create_app(settings)

    return _factory


@pytest.fixture
def auth_app(auth_app_factory: Callable[..., FastAPI]) -> FastAPI:
    return auth_app_factory()


@pytest.fixture
async def auth_client(auth_app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=auth_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client
    engine = getattr(auth_app.state, "engine", None)
    if engine is not None:
        await engine.dispose()


@pytest.fixture
def storage_app_factory(
    auth_app_factory: Callable[..., FastAPI],
    tmp_path: Path,
) -> Callable[..., FastAPI]:
    def _factory(**overrides: object) -> FastAPI:
        return auth_app_factory(
            local_storage_path=str(tmp_path / "storage"),
            **overrides,
        )

    return _factory


@pytest.fixture
async def storage_client(
    storage_app_factory: Callable[..., FastAPI],
) -> AsyncIterator[tuple[AsyncClient, FastAPI]]:
    app = storage_app_factory()
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client, app
    engine = getattr(app.state, "engine", None)
    if engine is not None:
        await engine.dispose()


@pytest.fixture
async def db_session(
    test_database_url: str,
    migrated_database: None,
) -> AsyncIterator[AsyncSession]:
    """Session bound to an outer transaction that is rolled back per test."""
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            session = AsyncSession(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            )
            try:
                yield session
            finally:
                await session.close()
                await transaction.rollback()
    finally:
        await engine.dispose()
