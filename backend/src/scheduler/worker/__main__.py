"""Worker process entry point: seed, poll the queue and run timed schedules."""

from __future__ import annotations

import logging
import threading
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler  # type: ignore[import-untyped]
from sqlalchemy import select

from scheduler.db import session_scope
from scheduler.models import OWNER_ID, AppSetting
from scheduler.seed.seeder import seed_on_startup
from scheduler.worker.queue import JobHandler, poll
from scheduler.worker.schedules import (
    discover_calendars_job,
    register,
    replan_job,
    sync_calendar_job,
)

logger = logging.getLogger(__name__)

# Schedules are registered by WK-02 and later packages. Keep the registry explicit so
# an unimplemented job kind is retried and eventually reported as failed, never dropped.
HANDLERS: dict[str, JobHandler] = {
    "discover_calendars": discover_calendars_job,
    "sync_calendar": sync_calendar_job,
    "replan": replan_job,
}


def scheduler_timezone() -> ZoneInfo:
    """Load the configured local timezone after the idempotent startup seeder runs."""
    with session_scope() as session:
        data = session.execute(
            select(AppSetting.data).where(
                AppSetting.user_id == OWNER_ID,
                AppSetting.section == "general",
            )
        ).scalar_one()
    return ZoneInfo(data["timezone"])


def main() -> None:
    seed_on_startup()
    timezone = scheduler_timezone()
    stop = threading.Event()
    poller = threading.Thread(target=poll, args=(HANDLERS, stop), name="job-poller", daemon=True)
    poller.start()
    scheduler = BlockingScheduler(timezone=timezone)
    register(scheduler)
    try:
        scheduler.start()
    except KeyboardInterrupt, SystemExit:
        logger.info("worker stopping")
    finally:
        stop.set()
        poller.join(timeout=5)


if __name__ == "__main__":
    main()
