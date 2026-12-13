"""Timed jobs (06-worker WK-02).

Only jobs whose handler exists are registered here: each later package adds its own
row when it lands (IN-05 ``calendar_sync``/``google_watch_renew``, WK-03
``habit_rollover``, WK-04 ``notifications_tick``/``overload_reminder``, WK-05
``heartbeat``/``watchdog``, IN-08 ``notion_mirror``, DP-07 ``pg_dump``, BE-24
``recurrences``, and the ``purge`` sweep). Registering a job ahead of its handler
would make every firing fail, so the gap is deliberate and visible.

Every firing goes through :func:`run_tracked`, which writes one ``scheduled_run``
row (started → ok/failed) so WK-05's watchdog can tell a dead worker from a job
that simply had nothing to do (NFR-3).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from apscheduler.schedulers.base import BaseScheduler  # type: ignore[import-untyped]
from sqlalchemy.orm import Session, sessionmaker

from scheduler.clock import now
from scheduler.db import SessionLocal
from scheduler.engine.types import Interval
from scheduler.models import Job, ScheduledRun
from scheduler.services import calendar_sync, calendar_watch, calendars, habits, planning, prayers
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings
from scheduler.worker.queue import session_scope_from

logger = logging.getLogger(__name__)

JobHandler = Callable[[Session], None]

#: Timed jobs act as the engine unless a package says otherwise (attribution, BE-02).
ENGINE_ACTOR = ActorContext("engine", auto_approved=True)

#: NFR-3: a run that starts within five minutes of its slot is not "missed".
MISFIRE_GRACE_SECONDS = 300
MAX_JOB_INSTANCES = 1


def _error_name(error: Exception) -> str:
    """Keep exception messages out of storage; integrations can carry credentials."""
    return type(error).__name__[:200]


def run_tracked(
    job_name: str,
    scheduled_for: datetime,
    handler: JobHandler,
    *,
    factory: sessionmaker[Session] = SessionLocal,
) -> None:
    """Run one scheduled job and record the attempt as a ``scheduled_run`` row.

    A failure is recorded and logged, not re-raised: APScheduler would only log it
    again, and the row is what the watchdog and the API read. Alerting a human is
    WK-04's dispatcher (``notifications_tick``); until it lands the failure is in
    ``scheduled_run.error`` and the worker log.
    """
    run_id = _start_run(job_name, scheduled_for, factory)
    try:
        with session_scope_from(factory) as session:
            handler(session)
    except Exception as error:  # noqa: BLE001 — one bad job must not kill the scheduler
        logger.exception("scheduled job failed (job=%s)", job_name)
        _finish_run(run_id, "failed", factory, error=error)
        return
    _finish_run(run_id, "ok", factory)


def _start_run(
    job_name: str,
    scheduled_for: datetime,
    factory: sessionmaker[Session],
) -> int | None:
    """Commit the ``started`` row on its own, so it survives a failing handler."""
    try:
        with session_scope_from(factory) as session:
            run = ScheduledRun(
                job_name=job_name,
                scheduled_for=scheduled_for,
                started_at=now(),
                status="started",
            )
            session.add(run)
            session.flush()
            return run.id
    except Exception:  # noqa: BLE001 — the insert itself failed; nothing to annotate
        logger.exception("could not record the scheduled run (job=%s)", job_name)
        return None


def _finish_run(
    run_id: int | None,
    status: str,
    factory: sessionmaker[Session],
    *,
    error: Exception | None = None,
) -> None:
    if run_id is None:
        return
    with session_scope_from(factory) as session:
        run = session.get(ScheduledRun, run_id)
        if run is None:
            logger.warning("scheduled_run row disappeared (id=%s)", run_id)
            return
        run.status = status
        run.error = _error_name(error) if error is not None else None
        run.finished_at = now()


# ---------- handlers ----------


def run_hourly_plan(session: Session) -> None:
    """RPL-1: the hourly re-plan pass."""
    planning.run(ENGINE_ACTOR, session, "hourly")


def ensure_prayer_instances(session: Session) -> None:
    """Top the prayer horizon back up to ``planning_window_days`` from today."""
    settings = get_settings(session)
    today = now().astimezone(ZoneInfo(settings.general.timezone)).date()
    window = settings.block_rules.planning_window_days
    prayers.ensure_instances(
        session,
        [today + timedelta(days=offset) for offset in range(window)],
    )


def rollover_habit_misses(session: Session) -> None:
    """WK-03: mark yesterday's undecided occurrences missed, in the settings timezone."""
    settings = get_settings(session)
    yesterday = now().astimezone(ZoneInfo(settings.general.timezone)).date() - timedelta(days=1)
    habits.rollover_misses(ENGINE_ACTOR, session, yesterday)


# ---------- registry ----------


@dataclass(frozen=True, slots=True)
class JobSpec:
    """One timed job: its name, the handler that exists, and its APScheduler trigger."""

    name: str
    handler: JobHandler
    trigger: dict[str, Any] = field(default_factory=dict)


SPECS: tuple[JobSpec, ...] = (
    JobSpec("hourly_plan", run_hourly_plan, {"trigger": "cron", "minute": 0}),
    JobSpec(
        "prayer_instances", ensure_prayer_instances, {"trigger": "cron", "hour": 0, "minute": 1}
    ),
    JobSpec("habit_rollover", rollover_habit_misses, {"trigger": "cron", "hour": 0, "minute": 5}),
)


def discover_calendars(session: Session) -> None:
    """IN-03: refresh the calendar list; queued by the OAuth callback, not on a timer."""
    result = calendars.discover(ActorContext("user"), session)
    logger.info(
        "calendar discovery: %d found, %d new, %d resolved",
        result.calendars,
        result.created,
        len(result.resolved),
    )


def discover_calendars_job(session: Session, _job: Job) -> None:
    """Queue entry point for ``discover_calendars``."""
    discover_calendars(session)


def sync_calendars(session: Session) -> None:
    """IN-05: read the calendars on the sync interval and re-plan when something moved."""
    summary = calendar_sync.sync_all(ENGINE_ACTOR, session)
    logger.info(
        "calendar sync: %d calendars, %d events, %d changed",
        summary.calendars,
        summary.events,
        summary.changed,
    )


def sync_calendar(session: Session, calendar_id: UUID) -> None:
    """IN-05 for one calendar — the push-notification path (IN-15 step 3)."""
    summary = calendar_sync.sync_calendar_by_id(ENGINE_ACTOR, session, calendar_id)
    logger.info("calendar sync (one): %d events, %d changed", summary.events, summary.changed)


def sync_calendar_job(session: Session, job: Job) -> None:
    """Queue entry point for ``sync_calendar``: the webhook's per-calendar sync."""
    sync_calendar(session, UUID(str(job.payload["calendar_id"])))


def replan(session: Session, job: Job) -> None:
    """D-29: the debounced re-plan every mutating service queues.

    The payload carries the trigger that won the merge and the intervals the action freed, so
    the planner sees the same hints the mutation meant it to have. ``planning.run`` persists the
    plan run and applies whatever is safe (`auto_apply`), which is what makes a task edit reach
    Google within seconds instead of waiting for the hourly pass.
    """
    payload = job.payload or {}
    released = tuple(
        Interval(
            start=datetime.fromisoformat(str(item["start"])),
            end=datetime.fromisoformat(str(item["end"])),
        )
        for item in payload.get("released") or []
        if isinstance(item, dict) and "start" in item and "end" in item
    )
    trigger = str(payload.get("trigger", "task_change"))
    run = planning.run(ENGINE_ACTOR, session, trigger, released=released)
    logger.info("replan: %s run %s (%s)", trigger, run.id, run.status)


def replan_job(session: Session, job: Job) -> None:
    """Queue entry point for ``replan``."""
    replan(session, job)


def renew_watches(session: Session) -> None:
    """IN-15: open or renew a push channel for every calendar that needs one."""
    summary = calendar_watch.ensure_watches(ENGINE_ACTOR, session)
    logger.info(
        "google watches: %d calendars, %d opened, %d renewed, %d failed",
        summary.calendars,
        summary.opened,
        summary.renewed,
        summary.failed,
    )


def _fire(spec: JobSpec, factory: sessionmaker[Session]) -> None:
    """APScheduler entry point: stamp the firing time, then run the handler tracked."""
    run_tracked(spec.name, now(), spec.handler, factory=factory)


def sync_interval_minutes(factory: sessionmaker[Session]) -> int:
    """IN-15: the configured interval, or the 1-minute fallback while a watch is unhealthy."""
    with session_scope_from(factory) as session:
        return calendar_watch.sync_interval_minutes(session)


def register(
    scheduler: BaseScheduler,
    *,
    factory: sessionmaker[Session] = SessionLocal,
    specs: tuple[JobSpec, ...] | None = None,
) -> None:
    """Add every implemented job to ``scheduler`` with the NFR-3 job options."""
    if specs is None:
        specs = SPECS + (
            JobSpec(
                "calendar_sync",
                sync_calendars,
                {"trigger": "interval", "minutes": sync_interval_minutes(factory)},
            ),
            # IN-15: renew push channels daily, well inside the 48-hour renewal margin.
            JobSpec(
                "google_watch_renew", renew_watches, {"trigger": "cron", "hour": 3, "minute": 20}
            ),
        )
    for spec in specs:
        scheduler.add_job(
            _fire,
            args=[spec, factory],
            id=spec.name,
            name=spec.name,
            replace_existing=True,
            coalesce=True,
            misfire_grace_time=MISFIRE_GRACE_SECONDS,
            max_instances=MAX_JOB_INSTANCES,
            **spec.trigger,
        )
