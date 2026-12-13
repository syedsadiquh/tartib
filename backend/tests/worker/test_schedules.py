"""WK-02: tracked scheduled jobs, and the registry of jobs that have handlers."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from scheduler.clock import now
from scheduler.models import Job, ScheduledRun
from scheduler.seed.seeder import seed
from scheduler.worker import schedules

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture()
def factory(db_session: Session, db_engine: Engine) -> sessionmaker[Session]:
    """Worker-style factory over the test engine; ``db_session`` empties the tables after."""
    return sessionmaker(bind=db_engine, expire_on_commit=False, future=True)


def _rows(factory: sessionmaker[Session]) -> list[ScheduledRun]:
    with factory() as session:
        return list(session.execute(select(ScheduledRun).order_by(ScheduledRun.id)).scalars())


def test_run_tracked_records_a_successful_run(factory: sessionmaker[Session]) -> None:
    handler: list[str] = []

    def handle(session: Session) -> None:
        handler.append("ran")

    schedules.run_tracked("hourly_plan", now(), handle, factory=factory)

    assert handler == ["ran"]
    (row,) = _rows(factory)
    assert (row.job_name, row.status) == ("hourly_plan", "ok")
    assert row.started_at is not None and row.finished_at is not None
    assert row.error is None


def test_run_tracked_records_a_failure_without_raising(
    factory: sessionmaker[Session],
) -> None:
    def handle(session: Session) -> None:
        raise RuntimeError("AlAdhan said 503")

    schedules.run_tracked("prayer_instances", now(), handle, factory=factory)

    (row,) = _rows(factory)
    assert row.status == "failed"
    assert row.finished_at is not None
    # Class name only: an integration error message can carry credentials.
    assert row.error == "RuntimeError"


def test_run_tracked_keeps_the_failed_row_when_the_handler_half_wrote(
    factory: sessionmaker[Session],
) -> None:
    """The handler's own writes roll back, but the failed attempt must survive."""

    def handle(session: Session) -> None:
        session.add(ScheduledRun(job_name="half", scheduled_for=now(), status="started"))
        session.flush()
        raise ValueError("boom")

    schedules.run_tracked("hourly_plan", now(), handle, factory=factory)

    rows = _rows(factory)
    assert [row.job_name for row in rows] == ["hourly_plan"]
    assert rows[0].status == "failed"


def test_register_only_schedules_jobs_whose_handler_exists(
    factory: sessionmaker[Session], db_session: Session
) -> None:
    seed(db_session)
    db_session.commit()
    scheduler = BackgroundScheduler(timezone=IST)
    schedules.register(scheduler, factory=factory)
    scheduler.start(paused=True)
    try:
        jobs = {job.id: job for job in scheduler.get_jobs()}
    finally:
        scheduler.shutdown(wait=False)

    assert set(jobs) == {
        "hourly_plan",
        "prayer_instances",
        "habit_rollover",
        "calendar_sync",
        "google_watch_renew",
    }
    # Each later package registers its own row when its handler lands.
    for absent in ("notifications_tick", "heartbeat", "watchdog", "recurrences"):
        assert absent not in jobs
    # IN-05: the sync interval is a setting, not a literal in the worker.
    assert jobs["calendar_sync"].trigger.interval == timedelta(minutes=5)

    hourly = jobs["hourly_plan"]
    assert "minute='0'" in str(hourly.trigger)
    assert hourly.coalesce is True
    assert hourly.max_instances == schedules.MAX_JOB_INSTANCES
    assert hourly.misfire_grace_time == schedules.MISFIRE_GRACE_SECONDS


def test_fire_stamps_the_run_and_calls_the_handler(factory: sessionmaker[Session]) -> None:
    seen: list[str] = []
    spec = schedules.JobSpec("hourly_plan", lambda session: seen.append("ran"))

    schedules._fire(spec, factory)

    assert seen == ["ran"]
    (row,) = _rows(factory)
    assert (row.job_name, row.status) == ("hourly_plan", "ok")


def test_hourly_plan_handler_asks_for_an_hourly_engine_pass(
    factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Any, ...]] = []

    def fake_run(actor: Any, session: Session, trigger: str) -> None:
        calls.append((actor.actor, actor.auto_approved, trigger))

    monkeypatch.setattr(schedules.planning, "run", fake_run)

    with factory() as session:
        schedules.run_hourly_plan(session)

    assert calls == [("engine", True, "hourly")]


def test_prayer_handler_tops_up_the_planning_window(
    db_session: Session, factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(db_session)
    db_session.commit()
    requested: list[list[Any]] = []

    def fake_ensure(session: Session, dates: list[Any], **kwargs: Any) -> dict[Any, Any]:
        requested.append(list(dates))
        return {}

    monkeypatch.setattr(schedules.prayers, "ensure_instances", fake_ensure)

    with factory() as session:
        settings = schedules.get_settings(session)
        window = settings.block_rules.planning_window_days
        schedules.ensure_prayer_instances(session)

    (dates,) = requested
    today = now().astimezone(ZoneInfo(settings.general.timezone)).date()
    assert len(dates) == window
    assert dates[0] == today
    assert dates[-1] == today + timedelta(days=window - 1)


def test_habit_rollover_targets_yesterday_in_the_settings_timezone(
    db_session: Session, factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(db_session)
    db_session.commit()
    called: list[tuple[str, Any]] = []

    def fake_rollover(actor: Any, session: Session, day: Any) -> list[Any]:
        called.append((actor.actor, day))
        return []

    monkeypatch.setattr(schedules.habits, "rollover_misses", fake_rollover)

    with factory() as session:
        settings = schedules.get_settings(session)
        today = now().astimezone(ZoneInfo(settings.general.timezone)).date()
        schedules.rollover_habit_misses(session)

    assert called == [("engine", today - timedelta(days=1))]


def test_every_registered_job_is_tracked(
    factory: sessionmaker[Session], db_session: Session
) -> None:
    """A job added outside ``run_tracked`` would leave the watchdog blind."""
    seed(db_session)
    db_session.commit()
    scheduler = BackgroundScheduler(timezone=IST)
    schedules.register(scheduler, factory=factory)
    scheduler.start(paused=True)
    try:
        pending = list(scheduler.get_jobs())
    finally:
        scheduler.shutdown(wait=False)

    names = {spec.name for spec in schedules.SPECS} | {"calendar_sync", "google_watch_renew"}
    assert [job.func for job in pending] == [schedules._fire] * len(pending)
    assert {job.id for job in pending} == names
    assert len(schedules.SPECS) == len({spec.name for spec in schedules.SPECS})


def test_a_replan_job_runs_the_planner_with_its_payload(
    factory: sessionmaker[Session], db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-29: the debounced replan is a queue job, and the worker must know its kind."""
    seed(db_session)
    db_session.commit()
    captured: dict[str, Any] = {}
    job = Job(
        kind="replan",
        payload={
            "trigger": "task_change",
            "released": [
                {"start": "2026-12-14T09:00:00+05:30", "end": "2026-12-14T09:30:00+05:30"}
            ],
        },
        run_after=now(),
        status="queued",
    )

    def fake_run(actor, session, trigger, *, released=(), **_kwargs):
        captured["trigger"] = trigger
        captured["released"] = [(item.start.isoformat(), item.end.isoformat()) for item in released]
        captured["actor"] = actor.actor
        return ScheduleRunStub()

    monkeypatch.setattr(schedules.planning, "run", fake_run)

    with factory() as session:
        schedules.replan_job(session, job)

    assert captured["trigger"] == "task_change"
    assert captured["actor"] == "engine"
    assert captured["released"] == [("2026-12-14T09:00:00+05:30", "2026-12-14T09:30:00+05:30")]


class ScheduleRunStub:
    """Just enough of ``PlanRunOut`` for the handler's log line."""

    id = "01a26dab-0000-0000-0000-000000000000"
    status = "proposed"


def test_every_enqueued_job_kind_has_a_handler() -> None:
    """A kind enqueued with no handler fails `UnknownJobKind` on every attempt.

    The worker's registry is deliberately explicit, so this is the guard that keeps a
    mutation from queueing work nobody can run (D-93).
    """
    import re
    from pathlib import Path

    source = Path(__file__).resolve().parents[2] / "src" / "scheduler"
    pattern = re.compile(r'enqueue\(\s*[A-Za-z_][A-Za-z_0-9]*\s*,\s*"([a-z_]+)"')
    kinds: dict[str, str] = {}
    for path in sorted(source.rglob("*.py")):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            kinds.setdefault(match.group(1), str(path.relative_to(source)))

    from scheduler.worker.__main__ import HANDLERS

    unhandled = {kind: where for kind, where in kinds.items() if kind not in HANDLERS}
    assert not unhandled, f"job kinds enqueued with no handler: {unhandled}"
    assert "replan" in kinds, "the guard is scanning nothing"
