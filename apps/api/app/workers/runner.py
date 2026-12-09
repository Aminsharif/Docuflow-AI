"""Background worker placeholder.

Phase 1 only establishes the process boundary. Extraction, outbox delivery and
cleanup job handlers are registered in later phases.
"""

import asyncio
import contextlib
import logging
import signal

from app.core.config import get_settings
from app.core.logging import configure_logging

logger = logging.getLogger("app.workers")


async def run(stop_event: asyncio.Event | None = None) -> None:
    """Wait until asked to stop. No job types are registered yet."""
    stop = stop_event or asyncio.Event()
    settings = get_settings()
    logger.info(
        "worker_started",
        extra={"environment": settings.app_env, "version": settings.app_version},
    )
    try:
        await stop.wait()
    finally:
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
