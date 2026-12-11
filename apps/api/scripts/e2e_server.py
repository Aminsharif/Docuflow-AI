"""Test-only combined API and worker process for Playwright E2E."""

import asyncio
import contextlib
import os

import uvicorn

from app.main import app
from app.workers.runner import run as run_worker


async def main() -> None:
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=int(os.environ.get("E2E_API_PORT", "8100")),
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(stop))
    try:
        await server.serve()
    finally:
        stop.set()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(worker, timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
