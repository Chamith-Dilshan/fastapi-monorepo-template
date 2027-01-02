import asyncio
import signal
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

import asyncpg
from sqlalchemy import case, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionFactory, engine
from app.core.logging import configure_logging, get_logger
from app.jobs.registry import (
    JOB_REGISTRY,
    JobContext,
    PermanentFailure,
    RetryLater,
)
from app.jobs.schedules import scheduler_loop
from app.models.job import Job, JobStatus

logger = get_logger("app.worker")


@dataclass(frozen=True)
class ClaimedJob:
    id: UUID
    task_name: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    worker_id: str


async def claim_next_job(
    worker_id: str,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
) -> ClaimedJob | None:
    factory = session_factory or AsyncSessionFactory
    instant = now or datetime.now(UTC)
    claimed: ClaimedJob | None = None
    async with factory() as session, session.begin():
        result = await session.execute(
            select(Job)
            .where(Job.status == JobStatus.QUEUED, Job.run_at <= instant)
            .order_by(Job.run_at, Job.created_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        row = result.scalar_one_or_none()
        if row is not None:
            row.status = JobStatus.RUNNING
            row.attempts += 1
            row.locked_at = instant
            row.locked_by = worker_id
            row.updated_at = instant
            row.finished_at = None
            await session.flush()
            claimed = ClaimedJob(
                id=row.id,
                task_name=row.task_name,
                payload=dict(row.payload),
                attempts=row.attempts,
                max_attempts=row.max_attempts,
                worker_id=worker_id,
            )
    return claimed


async def _mark_succeeded(
    claimed: ClaimedJob,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    now: datetime,
) -> bool:
    async with session_factory() as session, session.begin():
        result = cast(
            CursorResult[Any],
            await session.execute(
                update(Job)
                .where(
                    Job.id == claimed.id,
                    Job.status == JobStatus.RUNNING,
                    Job.locked_by == claimed.worker_id,
                )
                .values(
                    status=JobStatus.SUCCEEDED,
                    locked_at=None,
                    locked_by=None,
                    last_error=None,
                    finished_at=now,
                    updated_at=now,
                )
            ),
        )
    return bool(result.rowcount)


async def _mark_failed(
    claimed: ClaimedJob,
    error: Exception,
    *,
    session_factory: async_sessionmaker[AsyncSession],
    now: datetime,
) -> str | None:
    terminal = isinstance(error, PermanentFailure) or (
        claimed.attempts >= claimed.max_attempts
    )
    if terminal:
        status = JobStatus.DEAD
        run_at = now
        finished_at: datetime | None = now
    else:
        status = JobStatus.QUEUED
        if isinstance(error, RetryLater) and error.delay_seconds is not None:
            delay = error.delay_seconds
        else:
            delay = settings.JOB_RETRY_BASE_SECONDS * 2 ** (claimed.attempts - 1)
        delay = min(delay, settings.JOB_RETRY_MAX_SECONDS)
        run_at = now + timedelta(seconds=delay)
        finished_at = None

    async with session_factory() as session, session.begin():
        result = cast(
            CursorResult[Any],
            await session.execute(
                update(Job)
                .where(
                    Job.id == claimed.id,
                    Job.status == JobStatus.RUNNING,
                    Job.locked_by == claimed.worker_id,
                )
                .values(
                    status=status,
                    run_at=run_at,
                    locked_at=None,
                    locked_by=None,
                    last_error=type(error).__name__,
                    finished_at=finished_at,
                    updated_at=now,
                )
            ),
        )
    return status if result.rowcount else None


async def reap_stale_jobs(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    lease_seconds: int | None = None,
) -> int:
    instant = now or datetime.now(UTC)
    lease = (
        settings.JOB_LOCK_TIMEOUT_SECONDS if lease_seconds is None else lease_seconds
    )
    if lease < 1:
        raise ValueError("lease_seconds must be positive")
    expired_before = instant - timedelta(seconds=lease)
    dead_condition = Job.attempts >= Job.max_attempts
    result = cast(
        CursorResult[Any],
        await session.execute(
            update(Job)
            .where(
                Job.status == JobStatus.RUNNING,
                Job.locked_at < expired_before,
            )
            .values(
                status=case((dead_condition, JobStatus.DEAD), else_=JobStatus.QUEUED),
                run_at=instant,
                locked_at=None,
                locked_by=None,
                last_error="WorkerLeaseExpired",
                finished_at=case((dead_condition, instant), else_=None),
                updated_at=instant,
            )
        ),
    )
    return result.rowcount or 0


async def _heartbeat_loop(
    claimed: ClaimedJob,
    stop_event: asyncio.Event,
    *,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    interval = max(1, settings.JOB_LOCK_TIMEOUT_SECONDS // 3)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            return
        except TimeoutError:
            pass
        now = datetime.now(UTC)
        try:
            async with session_factory() as session, session.begin():
                result = cast(
                    CursorResult[Any],
                    await session.execute(
                        update(Job)
                        .where(
                            Job.id == claimed.id,
                            Job.status == JobStatus.RUNNING,
                            Job.locked_by == claimed.worker_id,
                        )
                        .values(locked_at=now, updated_at=now)
                    ),
                )
            if not result.rowcount:
                return
        except Exception as exc:
            logger.warning(
                "job_heartbeat_failed",
                job_id=str(claimed.id),
                error_type=type(exc).__name__,
            )


async def process_claimed_job(
    claimed: ClaimedJob,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionFactory
    handler = JOB_REGISTRY.get(claimed.task_name)
    heartbeat_stop = asyncio.Event()
    heartbeat = asyncio.create_task(
        _heartbeat_loop(claimed, heartbeat_stop, session_factory=factory)
    )
    try:
        if handler is None:
            raise PermanentFailure("no handler is registered for this job")
        context = JobContext(
            job_id=claimed.id,
            task_name=claimed.task_name,
            attempt=claimed.attempts,
            max_attempts=claimed.max_attempts,
        )
        await handler(context, claimed.payload)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        status = await _mark_failed(
            claimed,
            exc,
            session_factory=factory,
            now=datetime.now(UTC),
        )
        logger.warning(
            "job_attempt_failed",
            job_id=str(claimed.id),
            task_name=claimed.task_name,
            attempt=claimed.attempts,
            status=status or "lease_lost",
            error_type=type(exc).__name__,
        )
    else:
        updated = await _mark_succeeded(
            claimed,
            session_factory=factory,
            now=datetime.now(UTC),
        )
        logger.info(
            "job_succeeded" if updated else "job_completion_lease_lost",
            job_id=str(claimed.id),
            task_name=claimed.task_name,
            attempt=claimed.attempts,
        )
    finally:
        heartbeat_stop.set()
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


async def worker_loop(
    worker_id: str,
    notifications: asyncio.Event,
    stop_event: asyncio.Event,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionFactory
    while not stop_event.is_set():
        try:
            claimed = await claim_next_job(worker_id, session_factory=factory)
        except Exception as exc:
            logger.error(
                "job_claim_failed", worker_id=worker_id, error_type=type(exc).__name__
            )
            claimed = None
        if claimed is not None:
            logger.info(
                "job_started",
                job_id=str(claimed.id),
                task_name=claimed.task_name,
                attempt=claimed.attempts,
                worker_id=worker_id,
            )
            await process_claimed_job(claimed, session_factory=factory)
            continue

        notifications.clear()
        if stop_event.is_set():
            break
        try:
            await asyncio.wait_for(
                notifications.wait(), timeout=settings.WORKER_POLL_INTERVAL_SECONDS
            )
        except TimeoutError:
            pass


async def _reaper_loop(
    stop_event: asyncio.Event,
    *,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    interval = max(1, settings.JOB_LOCK_TIMEOUT_SECONDS // 3)
    while not stop_event.is_set():
        try:
            async with session_factory() as session, session.begin():
                recovered = await reap_stale_jobs(session)
            if recovered:
                logger.warning("stale_jobs_reaped", count=recovered)
        except Exception as exc:
            logger.error("job_reaper_failed", error_type=type(exc).__name__)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass


def _notification_dsn() -> str:
    return settings.database_url.set(drivername="postgresql").render_as_string(
        hide_password=False
    )


async def _listen_for_jobs(
    notifications: asyncio.Event,
    stop_event: asyncio.Event,
) -> None:
    while not stop_event.is_set():
        connection: asyncpg.Connection | None = None
        try:
            connection = cast(
                asyncpg.Connection, await asyncpg.connect(_notification_dsn())
            )

            def wake_workers(*_args: Any) -> None:
                notifications.set()

            await connection.add_listener("jobs_new", wake_workers)
            logger.info("job_listener_connected")
            while not stop_event.is_set():
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=max(5.0, settings.WORKER_POLL_INTERVAL_SECONDS * 5),
                    )
                except TimeoutError:
                    await connection.execute("SELECT 1")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("job_listener_disconnected", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(
                    stop_event.wait(), timeout=settings.WORKER_POLL_INTERVAL_SECONDS
                )
            except TimeoutError:
                pass
        finally:
            if connection is not None and not connection.is_closed():
                await connection.close()


async def run_worker() -> None:
    from app.jobs import tasks as _builtin_tasks  # noqa: F401

    stop_event = asyncio.Event()
    notifications = asyncio.Event()
    loop = asyncio.get_running_loop()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(stop_signal, stop_event.set)
        except NotImplementedError, RuntimeError:
            signal.signal(stop_signal, lambda _signum, _frame: stop_event.set())

    factory = AsyncSessionFactory
    workers = [
        asyncio.create_task(
            worker_loop(
                f"worker-{index}-{uuid4().hex[:8]}",
                notifications,
                stop_event,
                session_factory=factory,
            )
        )
        for index in range(settings.WORKER_CONCURRENCY)
    ]
    tasks = [
        *workers,
        asyncio.create_task(_listen_for_jobs(notifications, stop_event)),
        asyncio.create_task(scheduler_loop(stop_event, session_factory=factory)),
        asyncio.create_task(_reaper_loop(stop_event, session_factory=factory)),
    ]
    logger.info("worker_started", concurrency=len(workers))
    try:
        await asyncio.gather(*tasks)
    finally:
        stop_event.set()
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await engine.dispose()
        logger.info("worker_stopped")


def main() -> None:
    configure_logging()
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
