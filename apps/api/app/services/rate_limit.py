"""PostgreSQL-backed fixed-window rate limiting shared by all API workers."""

import hashlib
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.models import RateLimitCounter


class RateLimiter:
    """Increment a shared window counter and reject over-limit attempts."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._db = session
        self._settings = settings

    async def check(
        self,
        scope: str,
        key: str,
        *,
        limit: int,
        window_seconds: int,
        now: datetime | None = None,
    ) -> None:
        if not self._settings.rate_limit_enabled:
            return
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("rate limit and window must be positive")

        current = now or datetime.now(UTC)
        window_start = current.replace(microsecond=0) - timedelta(
            seconds=int(current.timestamp()) % window_seconds
        )
        key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
        window_end = window_start + timedelta(seconds=window_seconds)
        statement = (
            pg_insert(RateLimitCounter)
            .values(
                scope=scope,
                key_hash=key_hash,
                window_start=window_start,
                count=1,
                expires_at=window_end,
            )
            .on_conflict_do_update(
                index_elements=[
                    RateLimitCounter.scope,
                    RateLimitCounter.key_hash,
                    RateLimitCounter.window_start,
                ],
                set_={
                    "count": RateLimitCounter.count + 1,
                    "expires_at": window_end,
                    "updated_at": func.now(),
                },
            )
            .returning(RateLimitCounter.count)
        )
        count = int(await self._db.scalar(statement) or 1)
        await self._db.commit()

        if count > limit:
            retry_after = max(
                1,
                math.ceil(
                    (window_start + timedelta(seconds=window_seconds) - current).total_seconds()
                ),
            )
            raise AppError(
                "rate_limited",
                "Too many attempts. Try again later.",
                status_code=429,
                details={
                    "retry_after_seconds": retry_after,
                    "scope": scope,
                    "limit": limit,
                    "window_seconds": window_seconds,
                },
                headers={"Retry-After": str(retry_after)},
            )

    async def prune(self, now: datetime | None = None) -> int:
        """Delete counters whose window has ended; intended for a cleanup job."""
        cutoff = now or datetime.now(UTC)
        result = await self._db.execute(
            delete(RateLimitCounter).where(RateLimitCounter.expires_at < cutoff)
        )
        await self._db.commit()
        return int(getattr(result, "rowcount", 0) or 0)
