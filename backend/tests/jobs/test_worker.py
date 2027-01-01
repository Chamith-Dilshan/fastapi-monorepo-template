import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.jobs.registry import JobContext, PermanentFailure, RetryLater, enqueue, job
from app.models.job import Job, JobStatus
from app.worker import (
    _heartbeat_loop,
    _reaper_loop,
    claim_next_job,
    process_claimed_job,
    reap_stale_jobs,
    worker_loop,
)


@job("tests.jobs.worker_success")
async def worker_success(_context: JobContext, _payload: dict[str, Any]) -> None:
    return None


@job("tests.jobs.worker_retry")
async def worker_retry(_context: JobContext, _payload: dict[str, Any]) -> None:
    raise RetryLater(delay_seconds=30)


@job("tests.jobs.worker_permanent")
async def worker_permanent(_context: JobContext, _payload: dict[str, Any]) -> None:
    raise PermanentFailure("do not retry")


@job("tests.jobs.worker_error")
async def worker_error(_context: JobContext, _payload: dict[str, Any]) -> None:
    raise RuntimeError("temporary failure")


@job("tests.jobs.worker_wait")
async def worker_wait(_context: JobContext, _payload: dict[str, Any]) -> None:
    await asyncio.Event().wait()


@pytest_asyncio.fixture
async def job_factory(reset_database, db_engine):
    assert reset_database is None
    return async_sessionmaker(db_engine, expire_on_commit=False, class_=AsyncSession)


async def _enqueue(factory, task_name: str, *, max_attempts: int = 5) -> Job:
    async with factory() as session, session.begin():
        return await enqueue(session, task_name, max_attempts=max_attempts)


async def _load(factory, job_id) -> Job:
    async with factory() as session:
        return await session.get(Job, job_id)


@pytest.mark.asyncio
async def test_two_workers_claim_distinct_jobs(job_factory):
    first = await _enqueue(job_factory, "tests.jobs.worker_success")
    second = await _enqueue(job_factory, "tests.jobs.worker_success")

    claims = await asyncio.gather(
        claim_next_job("worker-a", session_factory=job_factory),
        claim_next_job("worker-b", session_factory=job_factory),
    )

    claimed_ids = {claim.id for claim in claims if claim is not None}
    assert claimed_ids == {first.id, second.id}


@pytest.mark.asyncio
async def test_claim_leaves_future_jobs_queued(job_factory):
    async with job_factory() as session, session.begin():
        queued = await enqueue(
            session,
            "tests.jobs.worker_success",
            run_at=datetime.now(UTC) + timedelta(hours=1),
        )

    assert await claim_next_job("worker-a", session_factory=job_factory) is None
    assert (await _load(job_factory, queued.id)).status == JobStatus.QUEUED


@pytest.mark.asyncio
async def test_successful_job_finishes_and_releases_its_lease(job_factory):
    queued = await _enqueue(job_factory, "tests.jobs.worker_success")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.SUCCEEDED
    assert stored.attempts == 1
    assert stored.locked_by is None
    assert stored.finished_at is not None


@pytest.mark.asyncio
async def test_retry_uses_capped_delay_and_keeps_job_queued(job_factory, monkeypatch):
    monkeypatch.setattr(settings, "JOB_RETRY_MAX_SECONDS", 20)
    queued = await _enqueue(job_factory, "tests.jobs.worker_retry")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    before = datetime.now(UTC)

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.QUEUED
    assert stored.attempts == 1
    assert stored.last_error == "RetryLater"
    assert before + timedelta(seconds=19) <= stored.run_at
    assert stored.run_at <= datetime.now(UTC) + timedelta(seconds=21)
    assert stored.locked_at is None


@pytest.mark.asyncio
async def test_permanent_failure_is_terminal(job_factory):
    queued = await _enqueue(job_factory, "tests.jobs.worker_permanent")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.DEAD
    assert stored.last_error == "PermanentFailure"
    assert stored.finished_at is not None


@pytest.mark.asyncio
async def test_unregistered_handler_is_marked_dead(job_factory):
    async with job_factory() as session, session.begin():
        queued = Job(task_name="removed.handler")
        session.add(queued)
        await session.flush()
        queued_id = queued.id
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued_id)
    assert stored.status == JobStatus.DEAD
    assert stored.last_error == "PermanentFailure"


@pytest.mark.asyncio
async def test_unexpected_error_uses_exponential_backoff(job_factory, monkeypatch):
    monkeypatch.setattr(settings, "JOB_RETRY_BASE_SECONDS", 4)
    monkeypatch.setattr(settings, "JOB_RETRY_MAX_SECONDS", 20)
    queued = await _enqueue(job_factory, "tests.jobs.worker_error", max_attempts=3)
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    before = datetime.now(UTC)

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.QUEUED
    assert stored.last_error == "RuntimeError"
    assert before + timedelta(seconds=3) <= stored.run_at
    assert stored.run_at <= datetime.now(UTC) + timedelta(seconds=5)


@pytest.mark.asyncio
async def test_final_unexpected_attempt_is_dead(job_factory):
    queued = await _enqueue(job_factory, "tests.jobs.worker_error", max_attempts=1)
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.DEAD
    assert stored.finished_at is not None


@pytest.mark.asyncio
async def test_successful_handler_cannot_complete_a_stolen_lease(job_factory):
    queued = await _enqueue(job_factory, "tests.jobs.worker_success")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    async with job_factory() as session, session.begin():
        await session.execute(
            update(Job)
            .where(Job.id == queued.id)
            .values(locked_by="replacement-worker")
        )

    await process_claimed_job(claimed, session_factory=job_factory)

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.RUNNING
    assert stored.locked_by == "replacement-worker"


@pytest.mark.asyncio
async def test_stale_job_reaper_requeues_or_marks_dead(job_factory):
    now = datetime.now(UTC)
    async with job_factory() as session, session.begin():
        retrying = Job(
            task_name="tests.jobs.worker_success",
            status=JobStatus.RUNNING,
            attempts=1,
            max_attempts=3,
            locked_at=now - timedelta(minutes=5),
            locked_by="dead-worker",
        )
        exhausted = Job(
            task_name="tests.jobs.worker_success",
            status=JobStatus.RUNNING,
            attempts=3,
            max_attempts=3,
            locked_at=now - timedelta(minutes=5),
            locked_by="dead-worker",
        )
        session.add_all([retrying, exhausted])
        await session.flush()
        retrying_id, exhausted_id = retrying.id, exhausted.id
        count = await reap_stale_jobs(session, now=now, lease_seconds=60)

    assert count == 2
    recovered = await _load(job_factory, retrying_id)
    terminal = await _load(job_factory, exhausted_id)
    assert recovered.status == JobStatus.QUEUED
    assert recovered.locked_by is None
    assert recovered.last_error == "WorkerLeaseExpired"
    assert terminal.status == JobStatus.DEAD
    assert terminal.finished_at == now


@pytest.mark.asyncio
async def test_stale_job_reaper_rejects_non_positive_lease(job_factory):
    async with job_factory() as session:
        with pytest.raises(ValueError, match="positive"):
            await reap_stale_jobs(session, lease_seconds=0)


@pytest.mark.asyncio
async def test_heartbeat_refreshes_the_active_lease(job_factory, monkeypatch):
    monkeypatch.setattr(settings, "JOB_LOCK_TIMEOUT_SECONDS", 3)
    queued = await _enqueue(job_factory, "tests.jobs.worker_success")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    before = (await _load(job_factory, queued.id)).locked_at
    stop = asyncio.Event()
    task = asyncio.create_task(
        _heartbeat_loop(claimed, stop, session_factory=job_factory)
    )
    await asyncio.sleep(1.1)
    stop.set()
    await task

    after = (await _load(job_factory, queued.id)).locked_at
    assert after is not None and before is not None and after > before


@pytest.mark.asyncio
async def test_heartbeat_stops_after_lease_is_reassigned(job_factory, monkeypatch):
    monkeypatch.setattr(settings, "JOB_LOCK_TIMEOUT_SECONDS", 3)
    queued = await _enqueue(job_factory, "tests.jobs.worker_success")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    async with job_factory() as session, session.begin():
        await session.execute(
            update(Job)
            .where(Job.id == queued.id)
            .values(locked_by="replacement-worker")
        )
    stop = asyncio.Event()
    task = asyncio.create_task(
        _heartbeat_loop(claimed, stop, session_factory=job_factory)
    )
    await asyncio.wait_for(task, timeout=2)


@pytest.mark.asyncio
async def test_worker_loop_stops_after_signal_when_queue_is_empty(
    job_factory, monkeypatch
):
    monkeypatch.setattr(settings, "WORKER_POLL_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)

    await worker_loop("worker-a", asyncio.Event(), stop, session_factory=job_factory)


@pytest.mark.asyncio
async def test_worker_loop_claims_after_a_database_notification(
    job_factory, monkeypatch
):
    monkeypatch.setattr(settings, "WORKER_POLL_INTERVAL_SECONDS", 0.1)
    notifications = asyncio.Event()
    stop = asyncio.Event()

    async def enqueue_after_waiting():
        await asyncio.sleep(0.02)
        await _enqueue(job_factory, "tests.jobs.worker_success")
        notifications.set()

    asyncio.get_running_loop().call_later(0.08, stop.set)
    await asyncio.gather(
        worker_loop("worker-a", notifications, stop, session_factory=job_factory),
        enqueue_after_waiting(),
    )

    async with job_factory() as session:
        stored = await session.scalar(select(Job))
    assert stored.status == JobStatus.SUCCEEDED


@pytest.mark.asyncio
async def test_worker_loop_retries_database_claim_failures(job_factory, monkeypatch):
    async def fail_claim(*_args, **_kwargs):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("app.worker.claim_next_job", fail_claim)
    monkeypatch.setattr(settings, "WORKER_POLL_INTERVAL_SECONDS", 0.01)
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)

    await worker_loop("worker-a", asyncio.Event(), stop, session_factory=job_factory)


@pytest.mark.asyncio
async def test_reaper_loop_recovers_expired_leases(job_factory, monkeypatch):
    monkeypatch.setattr(settings, "JOB_LOCK_TIMEOUT_SECONDS", 3)
    stale = Job(
        task_name="tests.jobs.worker_success",
        status=JobStatus.RUNNING,
        attempts=1,
        max_attempts=3,
        locked_at=datetime.now(UTC) - timedelta(minutes=5),
        locked_by="dead-worker",
    )
    async with job_factory() as session, session.begin():
        session.add(stale)
        await session.flush()
        stale_id = stale.id
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.02, stop.set)

    await _reaper_loop(stop, session_factory=job_factory)

    assert (await _load(job_factory, stale_id)).status == JobStatus.QUEUED


@pytest.mark.asyncio
async def test_cancelled_handler_keeps_job_for_reaper(job_factory):
    queued = await _enqueue(job_factory, "tests.jobs.worker_wait")
    claimed = await claim_next_job("worker-a", session_factory=job_factory)
    assert claimed is not None
    task = asyncio.create_task(
        process_claimed_job(claimed, session_factory=job_factory)
    )
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    stored = await _load(job_factory, queued.id)
    assert stored.status == JobStatus.RUNNING
