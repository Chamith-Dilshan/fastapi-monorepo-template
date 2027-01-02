import asyncio
from collections.abc import Callable
from typing import Any

import pytest

import app.worker as worker
from app.core.config import settings


class FakeConnection:
    def __init__(self) -> None:
        self.closed = False
        self.callback: Callable[..., None] | None = None

    async def add_listener(self, channel: str, callback: Callable[..., None]) -> None:
        assert channel == "jobs_new"
        self.callback = callback
        callback(self, 1, channel, "job-id")

    def is_closed(self) -> bool:
        return self.closed

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_listener_wakes_workers_and_closes_connection(monkeypatch):
    connection = FakeConnection()

    async def connect(_dsn: str) -> FakeConnection:
        return connection

    monkeypatch.setattr(worker.asyncpg, "connect", connect)
    notifications = asyncio.Event()
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.01, stop.set)

    await worker._listen_for_jobs(notifications, stop)

    assert notifications.is_set()
    assert connection.closed


@pytest.mark.asyncio
async def test_listener_reconnects_after_connection_failure(monkeypatch):
    monkeypatch.setattr(settings, "WORKER_POLL_INTERVAL_SECONDS", 0.01)
    connection = FakeConnection()
    attempts = 0

    async def connect(_dsn: str) -> FakeConnection:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("temporary connection failure")
        return connection

    monkeypatch.setattr(worker.asyncpg, "connect", connect)
    notifications = asyncio.Event()
    stop = asyncio.Event()
    asyncio.get_running_loop().call_later(0.03, stop.set)

    await worker._listen_for_jobs(notifications, stop)

    assert attempts >= 2
    assert notifications.is_set()
    assert connection.closed


@pytest.mark.asyncio
async def test_run_worker_starts_configured_workers_and_disposes_engine(monkeypatch):
    monkeypatch.setattr(settings, "WORKER_CONCURRENCY", 2)
    worker_ids: list[str] = []
    disposed = False

    async def fake_worker(
        worker_id: str,
        _notifications: asyncio.Event,
        stop_event: asyncio.Event,
        **_kwargs: Any,
    ) -> None:
        worker_ids.append(worker_id)
        if len(worker_ids) == 2:
            stop_event.set()

    async def wait_for_stop(*args: Any, **kwargs: Any) -> None:
        del kwargs
        stop_event = args[1] if len(args) > 1 else args[0]
        await stop_event.wait()

    class FakeEngine:
        async def dispose(self) -> None:
            nonlocal disposed
            disposed = True

    monkeypatch.setattr(worker, "worker_loop", fake_worker)
    monkeypatch.setattr(worker, "_listen_for_jobs", wait_for_stop)
    monkeypatch.setattr(worker, "scheduler_loop", wait_for_stop)
    monkeypatch.setattr(worker, "_reaper_loop", wait_for_stop)
    monkeypatch.setattr(worker, "engine", FakeEngine())

    await worker.run_worker()

    assert len(worker_ids) == 2
    assert disposed


def test_main_configures_logging_and_runs_worker(monkeypatch):
    calls: list[str] = []

    async def fake_run_worker() -> None:
        calls.append("worker")

    monkeypatch.setattr(worker, "configure_logging", lambda: calls.append("logging"))
    monkeypatch.setattr(worker, "run_worker", fake_run_worker)

    worker.main()

    assert calls == ["logging", "worker"]
