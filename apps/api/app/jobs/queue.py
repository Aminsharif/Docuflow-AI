"""PostgreSQL-backed durable job queue with SKIP LOCKED claiming."""

import asyncio
import contextlib
import logging
import random
import socket
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.domain.jobs import EXTRACT_INVOICE_JOB, JobStatus, extraction_dedupe_key
from app.jobs.registry import JobRegistry
from app.models import Job

logger = logging.getLogger(__name__)

TerminalFailureHandler = Callable[[AsyncSession, Job, str], Awaitable[None]]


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


def _error_code(exc: Exception) -> str:
    if isinstance(exc, UnknownJobTypeError):
        return "unknown_job_type"
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        return code[:100]
    if isinstance(exc, PermanentJobError):
        return exc.code[:100]
    return "job_failed"


class JobQueue:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        registry: JobRegistry,
        *,
        worker_id: str | None = None,
        heartbeat_interval_seconds: float | None = None,
        on_terminal_failure: TerminalFailureHandler | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._registry = registry
        self._worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        self._heartbeat_interval = (
            heartbeat_interval_seconds
            if heartbeat_interval_seconds is not None
            else max(0.1, settings.job_lease_seconds / 3)
        )
        if self._heartbeat_interval <= 0:
            raise ValueError("heartbeat_interval_seconds must be positive")
        self._on_terminal_failure = on_terminal_failure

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
        dedupe_key: str | None = None,
    ) -> Job:
        async with self._session_factory() as session:
            job = await self.enqueue_in_session(
                session,
                job_type,
                payload,
                available_at=available_at,
                max_attempts=max_attempts,
                dedupe_key=dedupe_key,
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
        dedupe_key: str | None = None,
    ) -> Job:
        """Add a job to an existing transaction; the caller commits."""
        resolved_attempts = (
            max_attempts if max_attempts is not None else self._settings.job_max_attempts
        )
        if resolved_attempts <= 0:
            raise ValueError("max_attempts must be positive")

        resolved_payload = payload or {}
        resolved_key = self._resolve_dedupe_key(job_type, resolved_payload, dedupe_key)
        if resolved_key is None:
            job = Job(
                type=job_type,
                payload_json=resolved_payload,
                status=JobStatus.PENDING.value,
                max_attempts=resolved_attempts,
                available_at=available_at or datetime.now(UTC),
            )
            session.add(job)
            await session.flush()
            return job

        statement = (
            pg_insert(Job)
            .values(
                id=uuid.uuid4(),
                type=job_type,
                payload_json=resolved_payload,
                status=JobStatus.PENDING.value,
                attempts=0,
                max_attempts=resolved_attempts,
                available_at=available_at or datetime.now(UTC),
                dedupe_key=resolved_key,
            )
            .on_conflict_do_nothing(
                index_elements=[Job.dedupe_key],
                index_where=text("status IN ('pending', 'running')"),
            )
            .returning(Job.id)
        )
        for _ in range(3):
            inserted_id = await session.scalar(statement)
            if inserted_id is not None:
                inserted = await session.get(Job, inserted_id)
                if inserted is not None:
                    return inserted
            existing = await session.scalar(
                select(Job).where(
                    Job.dedupe_key == resolved_key,
                    Job.status.in_((JobStatus.PENDING.value, JobStatus.RUNNING.value)),
                )
            )
            if existing is not None:
                return existing
        raise RuntimeError(f"Could not enqueue or reuse active job for {job_type}.")

    @staticmethod
    def _resolve_dedupe_key(
        job_type: str,
        payload: dict[str, Any],
        dedupe_key: str | None,
    ) -> str | None:
        key = dedupe_key
        if key is None and job_type == EXTRACT_INVOICE_JOB:
            raw_document_id = payload.get("document_id")
            if raw_document_id is not None and str(raw_document_id):
                key = extraction_dedupe_key(raw_document_id)
        if key is not None and len(key) > 255:
            raise ValueError("dedupe_key must be at most 255 characters")
        return key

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
            expired = (
                await session.scalars(
                    select(Job)
                    .where(*base_filter)
                    .order_by(Job.created_at, Job.id)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for job in expired:
                job.locked_at = None
                job.locked_by = None
                job.last_error = "lease_expired"
                if job.attempts >= job.max_attempts:
                    job.status = JobStatus.FAILED.value
                    if self._on_terminal_failure is not None:
                        await self._on_terminal_failure(session, job, "lease_expired")
                else:
                    job.status = JobStatus.PENDING.value
                    job.available_at = current
                reclaimed += 1
            await session.commit()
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

        heartbeat_stop = asyncio.Event()
        heartbeat_task = asyncio.create_task(self._heartbeat(job, heartbeat_stop))
        try:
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
        finally:
            heartbeat_stop.set()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat_task

    async def _heartbeat(self, job: Job, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._heartbeat_interval)
                return
            except TimeoutError:
                pass
            try:
                renewed = await self._renew_lease(job)
            except Exception:
                logger.exception("job_heartbeat_failed", extra={"job_id": str(job.id)})
                return
            if not renewed:
                logger.warning("job_lease_lost", extra={"job_id": str(job.id)})
                return

    async def _renew_lease(self, job: Job) -> bool:
        async with self._session_factory() as session:
            result = await session.execute(
                update(Job)
                .where(
                    Job.id == job.id,
                    Job.status == JobStatus.RUNNING.value,
                    Job.locked_by == self._worker_id,
                    Job.attempts == job.attempts,
                )
                .values(locked_at=datetime.now(UTC))
            )
            await session.commit()
        return bool(getattr(result, "rowcount", 0))

    async def _mark_succeeded(self, job: Job) -> None:
        async with self._session_factory() as session:
            result = await session.execute(
                update(Job)
                .where(
                    Job.id == job.id,
                    Job.status == JobStatus.RUNNING.value,
                    Job.locked_by == self._worker_id,
                    Job.attempts == job.attempts,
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
                    Job.attempts == job.attempts,
                )
                .values(**values)
            )
            if (
                getattr(result, "rowcount", 0)
                and permanent
                and self._on_terminal_failure is not None
            ):
                await self._on_terminal_failure(session, job, _error_code(exc))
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
