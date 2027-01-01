import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.jobs import tasks as _builtin_tasks  # noqa: F401
from app.jobs.registry import JobContext, job
from app.jobs.schedules import (
    CronSchedule,
    enqueue_due_schedules,
    scheduler_loop,
)
from app.models.job import Job


@job("tests.jobs.scheduled_noop")
async def scheduled_noop(_context: JobContext, _payload: dict[str, Any]) -> None:
    return None


@pytest_asyncio.fixture
async def schedule_factory(reset_database, db_engine):
    assert reset_database is None
    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


@pytest.mark.asyncio
async def test_schedule_creates_one_deduplicated_utc_slot(schedule_factory):
    schedule = CronSchedule(
        "test.every_minute", "tests.jobs.scheduled_noop", "* * * * *"
    )
    now = datetime(2027, 1, 1, 10, 5, 45, tzinfo=UTC)
    async with schedule_factory() as session, session.begin():
        first = await enqueue_due_schedules(session, now=now, schedules=(schedule,))
    async with schedule_factory() as session, session.begin():
        second = await enqueue_due_schedules(session, now=now, schedules=(schedule,))
    async with schedule_factory() as session:
        count = await session.scalar(select(func.count()).select_from(Job))
        stored = await session.scalar(select(Job))

    assert first == second
    assert count == 1
    assert stored.run_at == datetime(2027, 1, 1, 10, 5, tzinfo=UTC)
    assert stored.dedupe_key == "schedule:test.every_minute:20270101T1005Z"


@pytest.mark.asyncio
async def test_schedule_requires_timezone_aware_now(schedule_factory):
    async with schedule_factory() as session, session.begin():
        with pytest.raises(ValueError, match="timezone-aware"):
            await enqueue_due_schedules(
                session,
                now=datetime(2027, 1, 1),
                schedules=(),
            )


@pytest.mark.asyncio
async def test_scheduler_advisory_lock_allows_only_one_active_dispatch(
    schedule_factory,
):
    schedule = CronSchedule("test.locked", "tests.jobs.scheduled_noop", "* * * * *")
    now = datetime(2027, 1, 1, 10, 5, 45, tzinfo=UTC)
    async with schedule_factory() as first, first.begin():
        first_result = await enqueue_due_schedules(
            first, now=now, schedules=(schedule,)
        )
        async with schedule_factory() as second, second.begin():
            second_result = await enqueue_due_schedules(
                second, now=now, schedules=(schedule,)
            )

    assert len(first_result) == 1
    assert second_result == []


@pytest.mark.asyncio
async def test_scheduler_loop_dispatches_and_stops(schedule_factory, monkeypatch):
    monkeypatch.setattr(settings, "SCHEDULER_POLL_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)

    await scheduler_loop(stop, session_factory=schedule_factory)

    async with schedule_factory() as session:
        assert await session.scalar(select(func.count()).select_from(Job)) >= 1


@pytest.mark.asyncio
async def test_scheduler_loop_logs_and_recovers_from_a_tick_error(
    schedule_factory, monkeypatch
):
    async def fail_dispatch(*_args, **_kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("app.jobs.schedules.enqueue_due_schedules", fail_dispatch)
    monkeypatch.setattr(settings, "SCHEDULER_POLL_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)

    await scheduler_loop(stop, session_factory=schedule_factory)
