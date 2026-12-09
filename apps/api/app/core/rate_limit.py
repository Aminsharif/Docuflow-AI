"""Small in-process sliding-window rate limiter.

This protects a single API process. With multiple workers the effective limit is
multiplied, so Phase 5 must replace or supplement it with a shared store. It is
deliberately dependency-free and is not used for billing or security-critical
quotas.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from app.core.errors import AppError


class SlidingWindowRateLimiter:
    def __init__(
        self,
        *,
        limit: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be positive")
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        """Record an attempt or raise a 429 AppError."""
        now = self._clock()
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            cutoff = now - self._window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._limit:
                retry_after = max(1, math.ceil(bucket[0] + self._window - now))
                raise AppError(
                    "rate_limited",
                    "Too many attempts. Try again later.",
                    status_code=429,
                    details={"retry_after_seconds": retry_after},
                )

            bucket.append(now)
            if len(self._events) > 10_000:
                self._prune(now)

    def _prune(self, now: float) -> None:
        cutoff = now - self._window
        stale = [key for key, bucket in self._events.items() if not bucket or bucket[-1] <= cutoff]
        for key in stale:
            del self._events[key]
