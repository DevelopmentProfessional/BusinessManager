"""Dedicated entry point for staff API scheduled work."""

import logging
import signal
from datetime import datetime
from time import monotonic, sleep
from typing import Callable
from urllib.error import URLError
from urllib.request import urlopen

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlmodel import Session

from database import engine
from infrastructure.job_locks import (
    INVENTORY_REPLENISHMENT_LOCK_ID,
    WORKER_LOCK_NAMESPACE,
    postgres_advisory_lock,
)
from inventory_replenishment import run_scheduled_replenishment


logger = logging.getLogger(__name__)


def wait_for_staff_api_ready(
    timeout_seconds: float = 300,
    interval_seconds: float = 2,
    open_url: Callable = urlopen,
    sleep_fn: Callable = sleep,
    monotonic_fn: Callable = monotonic,
) -> None:
    """Wait for API startup and database bootstrap before running scheduled work."""
    deadline = monotonic_fn() + timeout_seconds
    while True:
        try:
            with open_url("http://127.0.0.1:8000/health", timeout=5) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            pass

        remaining = deadline - monotonic_fn()
        if remaining <= 0:
            raise RuntimeError("Staff API did not become ready before the worker startup timeout.")
        sleep_fn(min(interval_seconds, remaining))


def run_inventory_replenishment_job() -> None:
    try:
        with engine.connect() as lock_connection:
            with postgres_advisory_lock(
                lock_connection,
                WORKER_LOCK_NAMESPACE,
                INVENTORY_REPLENISHMENT_LOCK_ID,
            ) as acquired:
                if not acquired:
                    logger.info(
                        "Skipping inventory replenishment; another worker holds the job lock."
                    )
                    return
                with Session(engine) as session:
                    generated = run_scheduled_replenishment(session)
                    logger.info(
                        "Inventory replenishment schedule completed; %s draft order(s) changed.",
                        generated,
                    )
    except Exception:
        logger.exception("Scheduled inventory replenishment failed.")


def create_inventory_scheduler(
    scheduler_factory: Callable[..., BlockingScheduler] = BlockingScheduler,
) -> BlockingScheduler:
    scheduler = scheduler_factory(timezone="UTC")
    scheduler.add_job(
        run_inventory_replenishment_job,
        "interval",
        hours=1,
        id="inventory-replenishment",
        next_run_time=datetime.utcnow(),
        max_instances=1,
        coalesce=True,
    )
    return scheduler


def main() -> None:
    wait_for_staff_api_ready()
    scheduler = create_inventory_scheduler()

    def shutdown(_signum, _frame) -> None:
        if scheduler.running:
            scheduler.shutdown(wait=True)
        else:
            raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    scheduler.start()


if __name__ == "__main__":
    main()
