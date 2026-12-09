"""Dependency readiness probes.

The API process is healthy if it can serve requests; it is ready only if its
required dependencies are reachable. Probes run against the pooled SQLAlchemy
engine and never expose connection details to callers.
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def check_database(engine: AsyncEngine | None, *, probe_timeout: float = 2.0) -> bool:
    """Return True only when a one-statement query succeeds."""
    if engine is None:
        return False

    try:
        async with asyncio.timeout(probe_timeout):
            async with engine.connect() as connection:
                result = await connection.execute(text("SELECT 1"))
                value = result.scalar_one()
                return bool(value == 1)
    except Exception:
        return False
