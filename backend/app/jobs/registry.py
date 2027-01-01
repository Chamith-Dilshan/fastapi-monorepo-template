from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.job import Job

JobHandler = Callable[["JobContext", dict[str, Any]], Awaitable[Any]]
JOB_REGISTRY: dict[str, JobHandler] = {}


@dataclass(frozen=True)
class JobContext:
    job_id: UUID
    task_name: str
    attempt: int
    max_attempts: int


class RetryLater(Exception):
    def __init__(
        self,
        message: str = "retry requested",
        *,
        delay_seconds: float | None = None,
    ):
        super().__init__(message)
        if delay_seconds is not None and delay_seconds < 0:
            raise ValueError("delay_seconds must be non-negative")
        self.delay_seconds = delay_seconds


class PermanentFailure(Exception):
    """Marks a task failure as terminal without consuming retry attempts."""


def job(name: str) -> Callable[[JobHandler], JobHandler]:
    if not name or len(name) > 200:
        raise ValueError("job names must contain 1 to 200 characters")

    def register(handler: JobHandler) -> JobHandler:
        if name in JOB_REGISTRY and JOB_REGISTRY[name] is not handler:
            raise ValueError(f"job handler {name!r} is already registered")
        JOB_REGISTRY[name] = handler
        return handler

    return register


async def enqueue(
    session: AsyncSession,
    task_name: str,
    payload: dict[str, Any] | None = None,
    *,
    run_at: datetime | None = None,
    dedupe_key: str | None = None,
    max_attempts: int | None = None,
) -> Job:
    """Add work to the caller's transaction; a rollback also removes the job.

    PostgreSQL delivers `pg_notify` only after that transaction commits, so a
    worker is never woken for an uncommitted (or rolled-back) job.
    """
    if task_name not in JOB_REGISTRY:
        raise LookupError(f"no handler is registered for job {task_name!r}")
    if dedupe_key is not None and not dedupe_key:
        raise ValueError("dedupe_key must be non-empty when provided")
    due_at = run_at or datetime.now(UTC)
    if due_at.tzinfo is None:
        raise ValueError("run_at must be timezone-aware")
    attempts_limit = settings.JOB_MAX_ATTEMPTS if max_attempts is None else max_attempts
    if attempts_limit < 1:
        raise ValueError("max_attempts must be at least one")

    values = {
        "task_name": task_name,
        "payload": payload or {},
        "run_at": due_at,
        "max_attempts": attempts_limit,
        "dedupe_key": dedupe_key,
    }
    if dedupe_key is None:
        queued = Job(**values)
        session.add(queued)
        await session.flush()
    else:
        statement = (
            insert(Job)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[Job.dedupe_key],
                index_where=Job.dedupe_key.is_not(None),
            )
            .returning(Job.id)
        )
        inserted_id = await session.scalar(statement)
        if inserted_id is None:
            queued = await session.scalar(
                select(Job).where(Job.dedupe_key == dedupe_key)
            )
            if queued is None:
                raise RuntimeError("deduplicated job was not visible after conflict")
            return queued
        queued = await session.get(Job, inserted_id)
        if queued is None:
            raise RuntimeError("inserted job could not be loaded")

    await session.execute(select(func.pg_notify("jobs_new", str(queued.id))))
    return queued
