import logging
from contextlib import contextmanager
from datetime import datetime
from urllib.error import URLError

import pytest

import worker


class FakeScheduler:
    def __init__(self, **options):
        self.options = options
        self.job = None

    def add_job(self, function, trigger, **options):
        self.job = (function, trigger, options)


class FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None


class FakeEngine:
    def connect(self):
        return FakeConnection()


def test_worker_scheduler_preserves_replenishment_interval_and_overlap_guard():
    scheduler = worker.create_inventory_scheduler(FakeScheduler)

    assert scheduler.options == {"timezone": "UTC"}
    function, trigger, options = scheduler.job
    assert function is worker.run_inventory_replenishment_job
    assert trigger == "interval"
    assert options["hours"] == 1
    assert options["id"] == "inventory-replenishment"
    assert options["max_instances"] == 1
    assert options["coalesce"] is True
    assert isinstance(options["next_run_time"], datetime)


def test_worker_waits_until_staff_api_health_is_ready():
    attempts = []
    sleeps = []

    def open_url(url, timeout):
        attempts.append((url, timeout))
        if len(attempts) == 1:
            raise URLError("API is still starting")
        return FakeResponse()

    worker.wait_for_staff_api_ready(
        timeout_seconds=5,
        interval_seconds=1,
        open_url=open_url,
        sleep_fn=sleeps.append,
        monotonic_fn=lambda: 0,
    )

    assert attempts == [
        ("http://127.0.0.1:8000/health", 5),
        ("http://127.0.0.1:8000/health", 5),
    ]
    assert sleeps == [1]


def test_worker_startup_fails_explicitly_when_api_never_becomes_ready():
    current_time = [0]
    attempts = []

    def open_url(_url, timeout):
        assert timeout == 5
        attempts.append(True)
        raise URLError("API is unavailable")

    def advance_time(seconds):
        current_time[0] += seconds

    with pytest.raises(RuntimeError, match="Staff API did not become ready"):
        worker.wait_for_staff_api_ready(
            timeout_seconds=3,
            interval_seconds=2,
            open_url=open_url,
            sleep_fn=advance_time,
            monotonic_fn=lambda: current_time[0],
        )

    assert len(attempts) == 3


def test_inventory_replenishment_job_logs_completion(monkeypatch, caplog):
    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    session = FakeSession()
    monkeypatch.setattr(worker, "engine", FakeEngine())
    monkeypatch.setattr(worker, "Session", lambda _engine: session)
    monkeypatch.setattr(
        worker, "run_scheduled_replenishment", lambda actual: 2 if actual is session else 0
    )

    @contextmanager
    def acquired_lock(*_args):
        yield True

    monkeypatch.setattr(worker, "postgres_advisory_lock", acquired_lock)
    caplog.set_level(logging.INFO, logger="worker")

    worker.run_inventory_replenishment_job()

    assert "2 draft order(s) changed" in caplog.text


def test_inventory_replenishment_job_skips_when_another_worker_holds_lock(monkeypatch, caplog):
    monkeypatch.setattr(worker, "engine", FakeEngine())

    @contextmanager
    def busy_lock(*_args):
        yield False

    monkeypatch.setattr(worker, "postgres_advisory_lock", busy_lock)
    monkeypatch.setattr(
        worker,
        "Session",
        lambda _engine: pytest.fail("The job must not run when another worker owns the lock"),
    )
    caplog.set_level(logging.INFO, logger="worker")

    worker.run_inventory_replenishment_job()

    assert "another worker holds the job lock" in caplog.text
