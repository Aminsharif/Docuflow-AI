"""PostgreSQL-backed durable job queue with SKIP LOCKED claiming."""

import logging
import random
import socket
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.jobs import JobStatus
from app.jobs.registry import JobRegistry
from app.models import Job

logger = logging.getLogger(__name__)


class UnknownJobTypeError(Exception):
    """No handler is registered for the job type."""


class PermanentJobError(Exception):
    """A failure that retries cannot fix; the queue moves the job to failed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def compute_retry_delay(
    attempt: int,
    *,
    base_seconds: int,
    max_seconds: int,
    rng: Callable[[], float] = random.random,
) -> float:
    """Exponential backoff with 50–100% jitter, capped at max_seconds."""
    exponent = max(0, attempt - 1)
    raw: float = float(min(max_seconds, base_seconds * (2**exponent)))
    jitter: float = min(1.0, max(0.0, float(rng())))
    return raw * (0.5 + 0.5 * jitter)


def _sanitize_error(exc: Exception) -> str:
    message = str(exc).replace("\n", " ").strip()[:700]
    return f"{type(exc).__name__}: {message}"[:1000]


class JobQueue:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        registry: JobRegistry,
        *,
        worker_id: str | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._registry = registry
        self._worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"

    @property
    def worker_id(self) -> str:
        return self._worker_id

    async def enqueue(
        self,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        available_at: datetime | None = None,
        max_attempts: int | None = None,
    ) -> Job:
        async with self._session_factory() as session:
            job = await self.enqueue_in_session(
                session,
                job_type,
                payload,
                available_at=available_at,
                max_attempts=max_attempts,
            )
            await session.commit()
            await session.refresh(job)
        return job

    async def enqueue_in_session(
        self,
        session: AsyncSession,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        available_at: datetime | None = None,
        max_attempts: int | None = None,
    ) -> Job:
        """Add a job to an existing transaction; the caller commits."""
        resolved_attempts = (
            max_attempts if max_attempts is not None else self._settings.job_max_attempts
        )
        if resolved_attempts <= 0:
            raise ValueError("max_attempts must be positive")

        job = Job(
            type=job_type,
            payload_json=payload or {},
            status=JobStatus.PENDING.value,
            max_attempts=resolved_attempts,
            available_at=available_at or datetime.now(UTC),
        )
        session.add(job)
        await session.flush()
        return job

    async def claim(self, now: datetime | None = None) -> Job | None:
        current = now or datetime.now(UTC)
        async with self._session_factory() as session:
            statement = (
                select(Job)
                .where(
                    Job.status == JobStatus.PENDING.value,
                    Job.available_at <= current,
                    Job.attempts < Job.max_attempts,
                )
                .order_by(Job.available_at, Job.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = await session.scalar(statement)
            if job is None:
                return None

            job.status = JobStatus.RUNNING.value
            job.attempts += 1
            job.locked_at = current
            job.locked_by = self._worker_id
            await session.commit()
            await session.refresh(job)
            return job

    async def reclaim_expired(self, now: datetime | None = None) -> int:
        current = now or datetime.now(UTC)
        cutoff = current - timedelta(seconds=self._settings.job_lease_seconds)
        base_filter = (
            Job.status == JobStatus.RUNNING.value,
            Job.locked_at.is_not(None),
            Job.locked_at < cutoff,
        )
        reclaimed = 0
        async with self._session_factory() as session:
            exhausted = await session.execute(
                update(Job)
                .where(*base_filter, Job.attempts >= Job.max_attempts)
                .values(
                    status=JobStatus.FAILED.value,
                    locked_at=None,
                    locked_by=None,
                    last_error="lease_expired",
                )
            )
            recovered = await session.execute(
                update(Job)
                .where(*base_filter, Job.attempts < Job.max_attempts)
                .values(
                    status=JobStatus.PENDING.value,
                    available_at=current,
                    locked_at=None,
                    locked_by=None,
                    last_error="lease_expired",
                )
            )
            await session.commit()
            reclaimed = int(getattr(exhausted, "rowcount", 0) or 0) + int(
                getattr(recovered, "rowcount", 0) or 0
            )
        if reclaimed:
            logger.warning("jobs_reclaimed", extra={"job_count": reclaimed})
        return reclaimed

    async def run_once(self, now: datetime | None = None) -> bool:
        await self.reclaim_expired(now)
        job = await self.claim(now)
        if job is None:
            return False

        handler = self._registry.get(job.type)
        if handler is None:
            await self._record_failure(job, UnknownJobTypeError(f"No handler for {job.type}."))
            return True

        async with self._session_factory() as session:
            try:
                await handler(session, job)
                await session.commit()
            except Exception as exc:
                await session.rollback()
                await self._record_failure(job, exc)
                return True

        await self._mark_succeeded(job)
        return True

    async def _mark_succeeded(self, job: Job) -> None:
        async with self._session_factory() as session:
            result = await session.execute(
                update(Job)
                .where(
                    Job.id == job.id,
                    Job.status == JobStatus.RUNNING.value,
                    Job.locked_by == self._worker_id,
                )
                .values(
                    status=JobStatus.SUCCEEDED.value,
                    locked_at=None,
                    locked_by=None,
                    last_error=None,
                )
            )
            await session.commit()
        if not getattr(result, "rowcount", 0):
            logger.warning("job_success_not_recorded", extra={"job_id": str(job.id)})

    async def _record_failure(self, job: Job, exc: Exception) -> None:
        error = _sanitize_error(exc)
        permanent = isinstance(exc, (UnknownJobTypeError, PermanentJobError)) or (
            job.attempts >= job.max_attempts
        )
        values: dict[str, Any] = {
            "locked_at": None,
            "locked_by": None,
            "last_error": error,
        }
        if permanent:
            values["status"] = JobStatus.FAILED.value
        else:
            delay = compute_retry_delay(
                job.attempts,
                base_seconds=self._settings.job_retry_base_seconds,
                max_seconds=self._settings.job_retry_max_seconds,
            )
            values["status"] = JobStatus.PENDING.value
            values["available_at"] = datetime.now(UTC) + timedelta(seconds=delay)

        async with self._session_factory() as session:
            result = await session.execute(
                update(Job)
                .where(
                    Job.id == job.id,
                    Job.status == JobStatus.RUNNING.value,
                    Job.locked_by == self._worker_id,
                )
                .values(**values)
            )
            await session.commit()

        logger.warning(
            "job_failed" if permanent else "job_retry_scheduled",
            extra={
                "job_id": str(job.id),
                "job_type": job.type,
                "attempts": job.attempts,
            },
        )
        if not getattr(result, "rowcount", 0):
            logger.warning("job_failure_not_recorded", extra={"job_id": str(job.id)})
