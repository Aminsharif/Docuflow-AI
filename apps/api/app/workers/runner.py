"""Background worker process and polling loop."""

import asyncio
import contextlib
import logging
import signal
from typing import Protocol

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import create_engine, create_session_factory
from app.domain.jobs import DELETE_DOCUMENT_JOB, EXTRACT_INVOICE_JOB
from app.jobs.queue import JobQueue
from app.jobs.registry import JobRegistry
from app.services.demo import DemoCleanup
from app.services.job_failures import handle_extraction_terminal_failure
from app.services.outbox import OutboxDispatcher
from app.services.processing import build_extract_invoice_handler
from app.services.retention import (
    RetentionCleanup,
    build_delete_document_handler,
)
from app.storage.factory import create_storage

logger = logging.getLogger("app.workers")


class RunnableQueue(Protocol):
    async def run_once(self) -> bool: ...


class WorkerLoop:
    def __init__(self, queue: RunnableQueue, *, poll_interval_seconds: float) -> None:
        self._queue = queue
        self._poll_interval = poll_interval_seconds

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                worked = await self._queue.run_once()
            except Exception:
                logger.exception("worker_iteration_failed")
                worked = False

            if worked:
                continue

            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=self._poll_interval)


async def run(
    stop_event: asyncio.Event | None = None,
    *,
    queue: RunnableQueue | None = None,
    dispatcher: RunnableQueue | None = None,
    settings: Settings | None = None,
) -> None:
    resolved = settings or get_settings()
    configure_logging(resolved)
    stop = stop_event or asyncio.Event()
    engine = None
    demo_cleanup: DemoCleanup | None = None
    retention_cleanup: RetentionCleanup | None = None

    if queue is None:
        engine = create_engine(resolved)
        if engine is None:
            raise RuntimeError("DATABASE_URL is required to run the worker.")
        session_factory = create_session_factory(engine)
        storage = create_storage(resolved)
        registry = JobRegistry(
            {
                EXTRACT_INVOICE_JOB: build_extract_invoice_handler(resolved),
                DELETE_DOCUMENT_JOB: build_delete_document_handler(storage),
            }
        )
        queue = JobQueue(
            session_factory,
            resolved,
            registry,
            on_terminal_failure=handle_extraction_terminal_failure,
        )
        dispatcher = dispatcher or OutboxDispatcher(session_factory, resolved)
        demo_cleanup = DemoCleanup(session_factory, resolved, storage)
        retention_cleanup = RetentionCleanup(
            session_factory,
            resolved,
            storage,
            job_queue=queue,
        )

    logger.info(
        "worker_started",
        extra={"environment": resolved.app_env, "version": resolved.app_version},
    )
    try:
        loops = [WorkerLoop(queue, poll_interval_seconds=resolved.job_poll_interval_seconds)]
        if dispatcher is not None:
            loops.append(
                WorkerLoop(
                    dispatcher,
                    poll_interval_seconds=resolved.job_poll_interval_seconds,
                )
            )
        if demo_cleanup is not None and resolved.demo_mode:
            loops.append(
                WorkerLoop(
                    demo_cleanup,
                    poll_interval_seconds=resolved.job_poll_interval_seconds,
                )
            )
        if retention_cleanup is not None and resolved.document_retention_days > 0:
            loops.append(
                WorkerLoop(
                    retention_cleanup,
                    poll_interval_seconds=resolved.job_poll_interval_seconds,
                )
            )
        await asyncio.gather(*(worker.run(stop) for worker in loops))
    finally:
        if engine is not None:
            await engine.dispose()
        logger.info("worker_stopped")


async def _run_until_signalled() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            continue
    await run(stop)


def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_run_until_signalled())


if __name__ == "__main__":
    main()
