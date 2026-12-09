"""Dependency readiness probes.

The API process is healthy if it can serve requests; it is ready only if its
required dependencies are reachable. This probe uses the configured database URL
and never exposes connection details to callers.
"""

from contextlib import suppress

import asyncpg


async def check_database(database_url: str | None, *, connect_timeout: float = 2.0) -> bool:
    """Return True only when a one-statement query succeeds."""
    if not database_url:
        return False

    dsn = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    try:
        connection = await asyncpg.connect(dsn=dsn, timeout=connect_timeout)
    except Exception:
        return False

    try:
        value = await connection.fetchval("SELECT 1")
        return bool(value == 1)
    except Exception:
        return False
    finally:
        with suppress(Exception):
            await connection.close()
