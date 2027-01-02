import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from croniter import croniter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionFactory
from app.core.logging import get_logger
from app.jobs.registry import enqueue

logger = get_logger("app.jobs.scheduler")
_SCHEDULER_LOCK_ID = 1_224_675_395


@dataclass(frozen=True)
class CronSchedule:
    name: str
    task_name: str
    expression: str
    payload: dict[str, Any] = field(default_factory=dict)


SCHEDULES = (
    CronSchedule("housekeeping.cleanup", "housekeeping.cleanup", "0 3 * * *"),
    CronSchedule("jobs.prune", "jobs.prune_finished", "0 4 * * *"),
)


async def enqueue_due_schedules(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    schedules: Sequence[CronSchedule] = SCHEDULES,
) -> list[str]:
    """Queue the latest UTC slot per schedule under a transaction advisory lock."""
    locked = await session.scalar(
        select(func.pg_try_advisory_xact_lock(_SCHEDULER_LOCK_ID))
    )
    if not locked:
        return []

    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    instant = instant.astimezone(UTC)
    minute_after_now = instant.replace(second=0, microsecond=0) + timedelta(minutes=1)
    enqueued_ids: list[str] = []
    for schedule in schedules:
        slot = croniter(schedule.expression, minute_after_now).get_prev(datetime)
        if slot.tzinfo is None:
            slot = slot.replace(tzinfo=UTC)
        else:
            slot = slot.astimezone(UTC)
        key = f"schedule:{schedule.name}:{slot:%Y%m%dT%H%MZ}"
        queued = await enqueue(
            session,
            schedule.task_name,
            schedule.payload,
            run_at=slot,
            dedupe_key=key,
        )
        enqueued_ids.append(str(queued.id))
    return enqueued_ids


async def scheduler_loop(
    stop_event: asyncio.Event,
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionFactory
    while not stop_event.is_set():
        try:
            async with factory() as session, session.begin():
                ids = await enqueue_due_schedules(session)
            logger.info("schedule_tick_complete", slot_count=len(ids))
        except Exception as exc:
            logger.error("schedule_tick_failed", error_type=type(exc).__name__)
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=settings.SCHEDULER_POLL_INTERVAL_SECONDS
            )
        except TimeoutError:
            pass
