from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete
from sqlalchemy.engine import CursorResult

from app.cleanup import run_cleanup
from app.core.config import settings
from app.core.database import AsyncSessionFactory, commit_and_invalidate_users
from app.core.logging import get_logger
from app.jobs.registry import JobContext, job
from app.models.job import Job, JobStatus

logger = get_logger("app.jobs.tasks")


@job("housekeeping.cleanup")
async def cleanup_task(_context: JobContext, _payload: dict[str, Any]) -> None:
    async with AsyncSessionFactory() as session:
        removed = await run_cleanup(session)
        await commit_and_invalidate_users(session)
    logger.info("cleanup_job_finished", **removed)


@job("jobs.prune_finished")
async def prune_finished_jobs_task(
    _context: JobContext, _payload: dict[str, Any]
) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=settings.JOB_RETENTION_DAYS)
    async with AsyncSessionFactory() as session, session.begin():
        result = cast(
            CursorResult[Any],
            await session.execute(
                delete(Job).where(
                    Job.status.in_((JobStatus.SUCCEEDED, JobStatus.DEAD)),
                    Job.finished_at < cutoff,
                )
            ),
        )
        removed = result.rowcount or 0
    logger.info("finished_jobs_pruned", count=removed)
