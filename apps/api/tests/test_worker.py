"""Worker lifecycle placeholder test."""

import asyncio

from app.workers.runner import run


async def test_worker_stops_when_event_is_set() -> None:
    stop = asyncio.Event()
    task = asyncio.create_task(run(stop))
    await asyncio.sleep(0)

    stop.set()
    await asyncio.wait_for(task, timeout=1)
