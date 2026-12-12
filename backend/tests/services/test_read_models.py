"""BE-17 Today/Week assembly: current block progress, next prayer, proposals, meetings.

The API test asserts the response contract and the query budget; these drive the service
with real rows so the per-ref-type branches and the proposal builder are executed.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from scheduler.clock import reset as reset_clock
from scheduler.clock import set_fixed
from scheduler.models import (
    OWNER_ID,
    Calendar,
    ExternalEvent,
    Habit,
    HabitOccurrence,
    Placement,
    PlanRun,
    PrayerInstance,
    Task,
)
from scheduler.seed.seeder import seed
from scheduler.services import read_models

TZ = ZoneInfo("Asia/Kolkata")
DAY = date(2026, 12, 14)
AT = datetime(2026, 12, 14, 9, 30, tzinfo=TZ)


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    seed(db_session)
    db_session.commit()
    set_fixed(AT)
    try:
        yield db_session
    finally:
        reset_clock()


def _calendar(session: Session, **overrides) -> Calendar:
    values = {
        "user_id": OWNER_ID,
        "google_calendar_id": f"read-models-{uuid4()}",
        "summary": "Tasks",
        "color": "#4285F4",
        "access_role": "owner",
        "writable": True,
        "enabled": True,
        "read_meetings": True,
        "treat_as_busy": True,
    }
    values.update(overrides)
    calendar = Calendar(**values)
    session.add(calendar)
    session.commit()
    return calendar


def _task(session: Session, calendar: Calendar, **overrides) -> Task:
    values = {
        "user_id": OWNER_ID,
        "title": "Study",
        "est_min": 60,
        "priority_key": "normal",
        "split_key": "atomic",
        "calendar_id": calendar.id,
        "min_chunk_min": 30,
        "created_by": "user",
        "updated_by": "user",
    }
    values.update(overrides)
    task = Task(**values)
    session.add(task)
    session.commit()
    return task


def _habit(session: Session, calendar: Calendar, **overrides) -> Habit:
    values = {
        "user_id": OWNER_ID,
        "name": "Qur'an",
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
        "ideal_min": 30,
        "min_min": 15,
        "not_before": datetime.min.time(),
        "not_after": datetime.max.time(),
        "priority_key": "medium",
        "compressible": False,
        "state": "active",
        "active_from": date(2026, 12, 1),
        "streak_current": 4,
        "streak_best": 9,
        "consecutive_skips": 0,
        "calendar_id": calendar.id,
        "created_by": "user",
        "updated_by": "user",
    }
    values.update(overrides)
    habit = Habit(**values)
    session.add(habit)
    session.commit()
    return habit


def _placement(session: Session, calendar: Calendar, **overrides) -> Placement:
    values = {
        "user_id": OWNER_ID,
        "ref_type": "task",
        "ref_id": uuid4(),
        "kind": "task_chunk",
        "local_date": DAY,
        "start_at": AT.replace(hour=9, minute=0),
        "end_at": AT.replace(hour=10, minute=0),
        "calendar_id": calendar.id,
        "owner": "engine",
        "pinned": False,
        "meta": {"why": ["fits the window"], "chunk_index": 0, "chunk_count": 2},
        "created_by": "engine",
        "updated_by": "engine",
    }
    values.update(overrides)
    placement = Placement(**values)
    session.add(placement)
    session.commit()
    return placement


def _prayer(session: Session, at: datetime, name: str, state: str = "normal") -> PrayerInstance:
    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=at.date(),
        name=name,
        anchor_at=at,
        window_start=at - timedelta(minutes=20),
        window_end=at + timedelta(minutes=40),
        duration_min=30,
        state=state,
    )
    session.add(prayer)
    session.commit()
    return prayer


def test_today_reports_the_running_task_block_with_its_logged_minutes(
    session: Session,
) -> None:
    calendar = _calendar(session)
    task = _task(session, calendar, logged_min=15)
    placement = _placement(session, calendar, ref_id=task.id)

    view = read_models.today(session, instant=AT)

    assert view.current_block is not None
    assert view.current_block.id == placement.id
    assert view.current_block.progress_min == 15
    assert view.current_block.actions == ["+15", "+30", "done"]
    assert view.current_block.chunk_index == 0 and view.current_block.chunk_count == 2
    assert view.stats.planned_min == 60
    assert [block.id for block in view.up_next] == []


def test_today_reports_a_running_habit_block_from_its_occurrence(session: Session) -> None:
    calendar = _calendar(session)
    habit = _habit(session, calendar)
    occurrence = HabitOccurrence(
        habit_id=habit.id,
        date=DAY,
        state="scheduled",
        planned_min=30,
        actual_min=10,
    )
    session.add(occurrence)
    session.commit()
    _placement(session, calendar, ref_type="habit", ref_id=occurrence.id, kind="habit")

    view = read_models.today(session, instant=AT)

    assert view.current_block is not None
    assert view.current_block.progress_min == 10
    assert [row.habit_id for row in view.habits_today] == [habit.id]
    assert view.habits_today[0].actual_min == 10


def test_today_picks_the_next_prayer_and_measures_progress_since_the_previous_one(
    session: Session,
) -> None:
    _calendar(session)
    _prayer(session, AT.replace(hour=8, minute=0), "fajr", state="prayed")
    _prayer(session, AT.replace(hour=12, minute=0), "dhuhr")
    _prayer(session, AT.replace(hour=13, minute=0), "asr", state="qada")

    view = read_models.today(session, instant=AT)

    assert view.next_prayer is not None
    assert view.next_prayer.name == "dhuhr"
    assert view.next_prayer.countdown_min == 150
    assert 0 < view.next_prayer.progress_pct < 100


def test_today_skips_habits_that_are_not_due_and_warns_on_a_second_skip(
    session: Session,
) -> None:
    calendar = _calendar(session)
    due = _habit(session, calendar, consecutive_skips=2)
    _habit(session, calendar, name="Weekday only", weekdays=[6, 7])

    view = read_models.today(session, instant=AT)

    assert [row.habit_id for row in view.habits_today] == [due.id]
    assert view.habits_today[0].warning == "one more ends it"
    assert view.habits_today[0].planned_min == 30


def test_today_renders_proposals_with_their_calendar_and_actions(session: Session) -> None:
    calendar = _calendar(session)
    task = _task(session, calendar)
    habit = _habit(session, calendar)
    placement = _placement(session, calendar, ref_id=task.id)
    prayer = _prayer(session, AT.replace(hour=18, minute=0), "maghrib")
    interval = {
        "start": AT.replace(hour=9, minute=0).isoformat(),
        "end": AT.replace(hour=10, minute=0).isoformat(),
    }
    run = PlanRun(
        user_id=OWNER_ID,
        trigger="manual",
        status="proposed",
        input_hash="proposal-suite",
        requested_by="user",
        changes=[
            {
                "id": "c-move-task",
                "kind": "move",
                "group_key": f"task:{task.id}",
                "ref_type": "task",
                "ref_id": str(task.id),
                "placement_id": str(placement.id),
                "block_kind": "task_chunk",
                "title": task.title,
                "from_interval": interval,
                "to_interval": interval,
                "classification": "ask",
                "rule": "MIN_SHRINK",
                "reason": "the only fit",
                "why": ["prayer outranks it"],
                "requires": ["accept"],
            },
            {
                "id": "c-habit",
                "kind": "create",
                "group_key": f"habit:{habit.id}",
                "ref_type": "habit",
                "ref_id": str(habit.id),
                "placement_id": None,
                "block_kind": "habit",
                "title": habit.name,
                "to_interval": interval,
                "classification": "safe",
                "rule": "HAB_PLACE",
                "reason": "ideal slot",
                "why": [],
                "requires": [],
            },
            {
                "id": "c-prayer",
                "kind": "create",
                "group_key": "prayer",
                "ref_type": "prayer",
                "ref_id": str(prayer.id),
                "placement_id": None,
                "block_kind": "prayer",
                "title": "Maghrib",
                "to_interval": interval,
                "classification": "safe",
                "rule": "PRAYER_ANCHOR",
                "reason": "anchor",
                "why": [],
                "requires": [],
            },
            {
                "id": "c-qada",
                "kind": "create",
                "group_key": "qada",
                "ref_type": "prayer",
                "ref_id": str(prayer.id),
                "placement_id": None,
                "block_kind": "qada",
                "title": "Maghrib (qada)",
                "to_interval": interval,
                "classification": "safe",
                "rule": "QADA_ANCHOR",
                "reason": "anchor",
                "why": [],
                "requires": [],
            },
            {
                "id": "c-outside",
                "kind": "create",
                "group_key": "elsewhere",
                "ref_type": "task",
                "ref_id": str(task.id),
                "placement_id": None,
                "block_kind": "task_chunk",
                "title": "Tomorrow",
                "to_interval": {
                    "start": AT.replace(day=15).isoformat(),
                    "end": AT.replace(day=15, hour=10).isoformat(),
                },
                "classification": "safe",
                "rule": "PLACE",
                "reason": "-",
                "why": [],
                "requires": [],
            },
        ],
    )
    session.add(run)
    session.commit()

    view = read_models.today(session, instant=AT, proposals=True)

    # Equal start times sort by change id, which is what the calendar renders.
    assert [item.change_id for item in view.proposals] == [
        "c-habit",
        "c-move-task",
        "c-prayer",
        "c-qada",
    ]
    by_id = {item.change_id: item for item in view.proposals}
    assert by_id["c-move-task"].calendar_color == calendar.color
    assert by_id["c-move-task"].actions == ["accept", "not_now", "later_date", "drag"]
    assert by_id["c-habit"].actions == ["accept", "not_now", "drag"]
    assert by_id["c-prayer"].actions == ["accept", "not_now"]
    assert by_id["c-qada"].calendar_color == ""
    assert view.plan.proposed_run_id == run.id
    assert view.plan.ask_count == 1 and view.plan.safe_count == 4


def test_week_merges_meetings_into_the_day_and_totals_the_plan(session: Session) -> None:
    calendar = _calendar(session)
    _placement(session, calendar)
    session.add(
        ExternalEvent(
            calendar_id=calendar.id,
            google_event_id="week-meeting",
            summary="Standup",
            start_at=AT.replace(hour=14, minute=0),
            end_at=AT.replace(hour=14, minute=30),
        )
    )
    session.commit()

    view = read_models.week(session, DAY)

    assert [item.date for item in view.days] == [
        DAY + timedelta(days=offset) for offset in range(7)
    ]
    monday = view.days[0]
    assert [block.kind for block in monday.blocks] == ["task_chunk", "meeting"]
    assert monday.planned_min == 90
    assert view.total_planned_min == 90
    assert isinstance(UUID(str(monday.blocks[0].id)), UUID)
