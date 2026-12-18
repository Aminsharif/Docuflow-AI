"""Durable job queue tests against PostgreSQL."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.domain.jobs import EXTRACT_INVOICE_JOB, JobStatus
from app.jobs.queue import JobQueue, compute_retry_delay
from app.jobs.registry import JobRegistry
from app.models import Job

NOOP = "noop"


async def _ok_handler(session: AsyncSession, job: Job) -> None:
    return None


async def _fail_handler(session: AsyncSession, job: Job) -> None:
    raise RuntimeError("handler exploded")


@pytest.fixture(autouse=True)
async def clean_jobs(
    test_database_url: str,
    migrated_database: None,
) -> None:
    yield
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            await connection.execute(text("TRUNCATE TABLE jobs"))
    finally:
        await engine.dispose()


@pytest.fixture
async def session_factory(
    test_database_url: str,
    migrated_database: None,
) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(test_database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        await engine.dispose()


def _settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "app_env": "test",
        "job_max_attempts": 3,
        "job_retry_base_seconds": 1,
        "job_retry_max_seconds": 10,
        "job_lease_seconds": 60,
    }
    return Settings(**{**defaults, **overrides})  # type: ignore[arg-type]


def _queue(
    factory: async_sessionmaker[AsyncSession],
    *,
    registry: JobRegistry | None = None,
    worker_id: str = "worker-1",
    heartbeat_interval_seconds: float | None = None,
    on_terminal_failure: object | None = None,
    **settings_overrides: object,
) -> JobQueue:
    return JobQueue(
        factory,
        _settings(**settings_overrides),
        registry or JobRegistry({NOOP: _ok_handler}),
        worker_id=worker_id,
        heartbeat_interval_seconds=heartbeat_interval_seconds,
        on_terminal_failure=on_terminal_failure,  # type: ignore[arg-type]
    )


async def _load(factory: async_sessionmaker[AsyncSession], job_id: object) -> Job:
    async with factory() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        return job


async def test_enqueue_creates_pending_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)

    job = await queue.enqueue(NOOP, {"document_id": "d1"})

    assert job.status == JobStatus.PENDING.value
    assert job.attempts == 0
    assert job.payload_json == {"document_id": "d1"}


async def test_dedupe_key_reuses_active_job(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)

    first = await queue.enqueue(NOOP, {"document_id": "d1"}, dedupe_key="same")
    second = await queue.enqueue(NOOP, {"document_id": "d2"}, dedupe_key="same")

    assert second.id == first.id
    async with session_factory() as session:
        count = await session.scalar(text("select count(*) from jobs"))
    assert count == 1


async def test_extraction_jobs_are_single_flight_per_document(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)

    first = await queue.enqueue(EXTRACT_INVOICE_JOB, {"document_id": "doc-1"})
    second = await queue.enqueue(EXTRACT_INVOICE_JOB, {"document_id": "doc-1"})

    assert first.dedupe_key == "extract_invoice:doc-1"
    assert second.id == first.id


async def test_dedupe_key_is_reusable_after_terminal_failure(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(
        session_factory,
        registry=JobRegistry({NOOP: _fail_handler}),
        job_max_attempts=1,
    )
    first = await queue.enqueue(NOOP, dedupe_key="same")

    assert await queue.run_once() is True
    second = await queue.enqueue(NOOP, dedupe_key="same")

    assert second.id != first.id
    stored_first = await _load(session_factory, first.id)
    assert stored_first.status == JobStatus.FAILED.value


async def test_run_once_processes_and_marks_success(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)
    job = await queue.enqueue(NOOP)

    assert await queue.run_once() is True

    stored = await _load(session_factory, job.id)
    assert stored.status == JobStatus.SUCCEEDED.value
    assert stored.attempts == 1
    assert stored.locked_at is None
    assert stored.locked_by is None
    assert stored.last_error is None


async def test_heartbeat_renews_running_lease(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    release = asyncio.Event()

    async def blocked_handler(session: AsyncSession, job: Job) -> None:
        await release.wait()

    queue = _queue(
        session_factory,
        registry=JobRegistry({NOOP: blocked_handler}),
        heartbeat_interval_seconds=0.05,
    )
    job = await queue.enqueue(NOOP)
    before = datetime.now(UTC)
    running = asyncio.create_task(queue.run_once())
    try:
        await asyncio.sleep(0.2)
        stored = await _load(session_factory, job.id)
        assert stored.status == JobStatus.RUNNING.value
        assert stored.locked_at is not None
        assert stored.locked_at > before
    finally:
        release.set()
        await running


async def test_claim_skips_locked_rows(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)
    first = await queue.enqueue(NOOP)
    second = await queue.enqueue(NOOP)

    async with session_factory() as blocker:
        locked = await blocker.scalar(select(Job).where(Job.id == first.id).with_for_update())
        assert locked is not None
        claimed = await queue.claim()

    assert claimed is not None
    assert claimed.id == second.id


async def test_two_workers_claim_different_jobs(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    first_queue = _queue(session_factory, worker_id="worker-1")
    second_queue = _queue(session_factory, worker_id="worker-2")
    first = await first_queue.enqueue(NOOP)
    second = await second_queue.enqueue(NOOP)

    claimed_first, claimed_second = await asyncio.gather(
        first_queue.claim(),
        second_queue.claim(),
    )

    assert claimed_first is not None
    assert claimed_second is not None
    assert {claimed_first.id, claimed_second.id} == {first.id, second.id}
    assert await first_queue.claim() is None


async def test_failure_schedules_retry(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory, registry=JobRegistry({NOOP: _fail_handler}))
    job = await queue.enqueue(NOOP)
    before = datetime.now(UTC)

    assert await queue.run_once() is True

    stored = await _load(session_factory, job.id)
    assert stored.status == JobStatus.PENDING.value
    assert stored.attempts == 1
    assert stored.locked_at is None
    assert stored.last_error is not None
    assert stored.last_error.startswith("RuntimeError:")
    assert stored.available_at > before
    assert await queue.claim() is None


async def test_exhausted_attempts_become_terminal(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(
        session_factory,
        registry=JobRegistry({NOOP: _fail_handler}),
        job_max_attempts=1,
    )
    job = await queue.enqueue(NOOP)

    await queue.run_once()

    stored = await _load(session_factory, job.id)
    assert stored.status == JobStatus.FAILED.value
    assert stored.attempts == 1
    assert stored.locked_at is None


async def test_terminal_failure_hook_runs_once(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[tuple[str, str]] = []

    async def hook(session: AsyncSession, job: Job, error_code: str) -> None:
        calls.append((str(job.id), error_code))

    queue = _queue(
        session_factory,
        registry=JobRegistry({NOOP: _fail_handler}),
        job_max_attempts=1,
        on_terminal_failure=hook,
    )
    job = await queue.enqueue(NOOP)

    await queue.run_once()

    assert calls == [(str(job.id), "job_failed")]


async def test_unknown_job_type_fails_permanently(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory, registry=JobRegistry())
    job = await queue.enqueue("mystery")

    await queue.run_once()

    stored = await _load(session_factory, job.id)
    assert stored.status == JobStatus.FAILED.value
    assert stored.last_error is not None
    assert "UnknownJobTypeError" in stored.last_error


async def test_expired_lease_is_reclaimed(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory)
    job = await queue.enqueue(NOOP)
    claimed = await queue.claim()
    assert claimed is not None

    async with session_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        stored.locked_at = datetime.now(UTC) - timedelta(seconds=120)
        await session.commit()

    assert await queue.reclaim_expired() == 1

    recovered = await _load(session_factory, job.id)
    assert recovered.status == JobStatus.PENDING.value
    assert recovered.locked_at is None
    assert recovered.last_error == "lease_expired"

    reclaimed = await queue.claim()
    assert reclaimed is not None
    assert reclaimed.attempts == 2


async def test_expired_exhausted_lease_fails(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    queue = _queue(session_factory, job_max_attempts=1)
    job = await queue.enqueue(NOOP)
    assert await queue.claim() is not None

    async with session_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        stored.locked_at = datetime.now(UTC) - timedelta(seconds=120)
        await session.commit()

    assert await queue.reclaim_expired() == 1

    stored = await _load(session_factory, job.id)
    assert stored.status == JobStatus.FAILED.value


async def test_expired_exhausted_lease_calls_terminal_hook(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    calls: list[str] = []

    async def hook(session: AsyncSession, job: Job, error_code: str) -> None:
        calls.append(error_code)

    queue = _queue(
        session_factory,
        job_max_attempts=1,
        on_terminal_failure=hook,
    )
    job = await queue.enqueue(NOOP)
    assert await queue.claim() is not None

    async with session_factory() as session:
        stored = await session.get(Job, job.id)
        assert stored is not None
        stored.locked_at = datetime.now(UTC) - timedelta(seconds=120)
        await session.commit()

    assert await queue.reclaim_expired() == 1
    assert calls == ["lease_expired"]


def test_backoff_is_capped_and_jittered() -> None:
    low = compute_retry_delay(3, base_seconds=5, max_seconds=100, rng=lambda: 0.0)
    high = compute_retry_delay(3, base_seconds=5, max_seconds=100, rng=lambda: 1.0)
    capped = compute_retry_delay(10, base_seconds=5, max_seconds=30, rng=lambda: 1.0)

    assert low == 10.0
    assert high == 20.0
    assert capped == 30.0
