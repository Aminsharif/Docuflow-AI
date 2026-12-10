"""Job handler registry."""

from collections.abc import Awaitable, Callable, Mapping

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job

JobHandler = Callable[[AsyncSession, Job], Awaitable[None]]


class JobRegistry:
    def __init__(self, handlers: Mapping[str, JobHandler] | None = None) -> None:
        self._handlers = dict(handlers or {})

    def register(self, job_type: str, handler: JobHandler) -> None:
        self._handlers[job_type] = handler

    def get(self, job_type: str) -> JobHandler | None:
        return self._handlers.get(job_type)

    @property
    def types(self) -> frozenset[str]:
        return frozenset(self._handlers)
