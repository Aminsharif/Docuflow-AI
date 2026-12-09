"""Migration round-trip and schema presence tests."""

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine


def test_migrations_round_trip(alembic_config: Config) -> None:
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")


async def test_core_tables_exist(
    test_database_url: str,
    migrated_database: None,
) -> None:
    engine = create_async_engine(test_database_url)
    try:
        async with engine.connect() as connection:
            tables = await connection.run_sync(
                lambda sync_connection: set(inspect(sync_connection).get_table_names())
            )
    finally:
        await engine.dispose()

    assert {
        "users",
        "organizations",
        "organization_members",
        "sessions",
        "invitations",
        "alembic_version",
    } <= tables
