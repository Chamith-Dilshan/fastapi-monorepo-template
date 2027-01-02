from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.jobs import tasks
from app.jobs.registry import JobContext
from app.models.job import Job, JobStatus


@pytest_asyncio.fixture
async def task_factory(reset_database, db_engine):
    assert reset_database is None
    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


def _context(task_name: str) -> JobContext:
    return JobContext(
        job_id=uuid4(),
        task_name=task_name,
        attempt=1,
        max_attempts=5,
    )


@pytest.mark.asyncio
async def test_cleanup_job_runs_and_commits_through_its_session(
    task_factory, monkeypatch
):
    monkeypatch.setattr(tasks, "AsyncSessionFactory", task_factory)

    await tasks.cleanup_task(_context("housekeeping.cleanup"), {})

    async with task_factory() as session:
        assert await session.scalar(select(Job.id)) is None


@pytest.mark.asyncio
async def test_prune_job_removes_only_expired_finished_jobs(task_factory, monkeypatch):
    monkeypatch.setattr(tasks, "AsyncSessionFactory", task_factory)
    monkeypatch.setattr(settings, "JOB_RETENTION_DAYS", 30)
    now = datetime.now(UTC)
    old_success = Job(
        task_name="test.old_success",
        status=JobStatus.SUCCEEDED,
        finished_at=now - timedelta(days=31),
    )
    old_dead = Job(
        task_name="test.old_dead",
        status=JobStatus.DEAD,
        finished_at=now - timedelta(days=31),
    )
    recent = Job(
        task_name="test.recent",
        status=JobStatus.SUCCEEDED,
        finished_at=now - timedelta(days=1),
    )
    running = Job(
        task_name="test.running",
        status=JobStatus.RUNNING,
        locked_at=now,
        locked_by="worker",
    )
    async with task_factory() as session, session.begin():
        session.add_all([old_success, old_dead, recent, running])
        await session.flush()
        old_ids = {old_success.id, old_dead.id}
        remaining_ids = {recent.id, running.id}

    await tasks.prune_finished_jobs_task(_context("jobs.prune_finished"), {})

    async with task_factory() as session:
        stored_ids = set((await session.scalars(select(Job.id))).all())
    assert not old_ids.intersection(stored_ids)
    assert remaining_ids.issubset(stored_ids)
