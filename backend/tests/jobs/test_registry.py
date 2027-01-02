from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import func, select

from app.jobs.registry import JobContext, RetryLater, enqueue, job
from app.models.job import Job


@job("tests.jobs.registry_noop")
async def registry_noop(_context: JobContext, _payload: dict[str, Any]) -> None:
    return None


@pytest.mark.asyncio
async def test_enqueue_uses_the_callers_transaction(db_session):
    queued = await enqueue(db_session, "tests.jobs.registry_noop")
    queued_id = queued.id
    await db_session.rollback()

    result = await db_session.scalar(select(Job).where(Job.id == queued_id))
    assert result is None


@pytest.mark.asyncio
async def test_enqueue_deduplicates_non_null_keys(db_session):
    first = await enqueue(
        db_session,
        "tests.jobs.registry_noop",
        {"source": "test"},
        dedupe_key="tests:duplicate",
    )
    second = await enqueue(
        db_session,
        "tests.jobs.registry_noop",
        {"source": "ignored"},
        dedupe_key="tests:duplicate",
    )

    assert first.id == second.id
    assert second.payload == {"source": "test"}
    assert await db_session.scalar(select(func.count()).select_from(Job)) == 1


@pytest.mark.asyncio
async def test_enqueue_rejects_unknown_tasks_and_invalid_values(db_session):
    with pytest.raises(LookupError):
        await enqueue(db_session, "tests.jobs.missing")
    with pytest.raises(ValueError, match="timezone-aware"):
        await enqueue(
            db_session,
            "tests.jobs.registry_noop",
            run_at=datetime(2027, 1, 1),
        )
    with pytest.raises(ValueError, match="max_attempts"):
        await enqueue(db_session, "tests.jobs.registry_noop", max_attempts=0)
    with pytest.raises(ValueError, match="non-negative"):
        RetryLater(delay_seconds=-1)


def test_job_decorator_rejects_invalid_and_duplicate_names():
    with pytest.raises(ValueError, match="1 to 200"):
        job("")

    async def handler(_context: JobContext, _payload: dict[str, Any]) -> None:
        return None

    with pytest.raises(ValueError, match="already registered"):
        job("tests.jobs.registry_noop")(handler)
