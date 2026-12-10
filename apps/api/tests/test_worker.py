"""Worker polling loop tests."""

import asyncio

from app.workers.runner import WorkerLoop, run


class _FakeQueue:
    def __init__(self) -> None:
        self.calls = 0

    async def run_once(self) -> bool:
        self.calls += 1
        return False


async def test_worker_loop_polls_and_stops() -> None:
    queue = _FakeQueue()
    loop = WorkerLoop(queue, poll_interval_seconds=0.01)
    stop = asyncio.Event()
    task = asyncio.create_task(loop.run(stop))

    await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(task, timeout=1)

    assert queue.calls >= 1


async def test_worker_run_accepts_injected_queue() -> None:
    queue = _FakeQueue()
    stop = asyncio.Event()
    task = asyncio.create_task(run(stop, queue=queue))
    await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(task, timeout=1)

    assert queue.calls >= 1


async def test_worker_run_processes_injected_dispatcher() -> None:
    queue = _FakeQueue()
    dispatcher = _FakeQueue()
    stop = asyncio.Event()
    task = asyncio.create_task(run(stop, queue=queue, dispatcher=dispatcher))
    await asyncio.sleep(0.02)
    stop.set()
    await asyncio.wait_for(task, timeout=1)

    assert queue.calls >= 1
    assert dispatcher.calls >= 1
