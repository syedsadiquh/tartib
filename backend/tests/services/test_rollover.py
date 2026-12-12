"""WK-03: the nightly habit rollover marks yesterday's undecided occurrences missed."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import reset as reset_clock
from scheduler.clock import set_fixed
from scheduler.models import OWNER_ID, Activity, EngineLog, Habit, HabitOccurrence
from scheduler.seed.seeder import seed
from scheduler.services import habits
from scheduler.services.actor import ActorContext

DAY = date(2026, 12, 14)  # a Monday
ACTOR = ActorContext("engine", auto_approved=True)


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    seed(db_session)
    db_session.commit()
    try:
        yield db_session
    finally:
        reset_clock()


def _habit(session: Session, **overrides: object) -> Habit:
    values: dict[str, object] = {
        "user_id": OWNER_ID,
        "name": "Gym",
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
        "ideal_min": 45,
        "min_min": 30,
        "not_before": time(6, 0),
        "not_after": time(22, 0),
        "priority_key": "medium",
        "compressible": False,
        "state": "active",
        "active_from": date(2026, 12, 1),
        "streak_current": 5,
        "streak_best": 9,
        "consecutive_skips": 0,
        "created_by": "user",
        "updated_by": "user",
    }
    values.update(overrides)
    habit = Habit(**values)
    session.add(habit)
    session.commit()
    return habit


def _occurrence(session: Session, habit: Habit, state: str) -> HabitOccurrence:
    occurrence = HabitOccurrence(
        habit_id=habit.id, date=DAY, state=state, planned_min=habit.ideal_min, actual_min=0
    )
    session.add(occurrence)
    session.commit()
    return occurrence


def _row(session: Session, habit: Habit) -> HabitOccurrence:
    session.expire_all()
    found = session.scalar(
        select(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id, HabitOccurrence.date == DAY
        )
    )
    assert found is not None
    return found


def test_a_decided_habit_that_was_never_touched_is_marked_missed(session: Session) -> None:
    set_fixed(datetime(2026, 12, 15, 0, 5, tzinfo=UTC))
    habit = _habit(session)
    _occurrence(session, habit, "scheduled")

    missed = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    assert missed == [habit.id]
    row = _row(session, habit)
    assert row.state == "missed"
    assert row.decided_at is not None
    assert row.decided_by == "engine"
    assert row.decided_auto_approved is True
    session.refresh(habit)
    assert habit.streak_current == 0  # HAB-9: a miss breaks the streak at once
    assert habit.streak_best == 9  # … but the best is history
    assert habit.state == "active"  # D-17: a miss does not end the habit


def test_the_miss_is_logged_as_a_system_entry_and_an_activity_row(session: Session) -> None:
    habit = _habit(session)
    _occurrence(session, habit, "scheduled")

    habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    log = session.scalars(select(EngineLog).where(EngineLog.subject_id == habit.id)).one()
    assert log.category == "system"
    assert log.rule == habits.ROLLOVER_RULE
    assert log.title == "Gym missed — streak reset"
    assert log.effect["date"] == DAY.isoformat()

    activity = session.scalars(
        select(Activity).where(Activity.entity_id == habit.id, Activity.kind == "missed")
    ).one()
    assert activity.summary == "Gym missed — streak reset"


def test_a_missing_occurrence_is_created_and_missed(session: Session) -> None:
    habit = _habit(session)

    missed = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    assert missed == [habit.id]
    assert _row(session, habit).state == "missed"


def test_done_and_skipped_occurrences_are_left_alone(session: Session) -> None:
    done = _habit(session, name="Qur'an")
    skipped = _habit(session, name="Walk", streak_current=2)
    _occurrence(session, done, "done")
    _occurrence(session, skipped, "skipped")

    missed = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    assert missed == []
    assert _row(session, done).state == "done"
    assert _row(session, skipped).state == "skipped"
    session.refresh(done)
    session.refresh(skipped)
    assert done.streak_current == 5
    assert skipped.streak_current == 2


def test_ended_and_archived_habits_are_never_missed(session: Session) -> None:
    ended = _habit(
        session, name="Old gym", state="ended", ended_at=datetime(2026, 12, 10, tzinfo=UTC)
    )
    archived = _habit(
        session, name="Old read", state="archived", archived_at=datetime(2026, 12, 9, tzinfo=UTC)
    )

    missed = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    assert missed == []
    for habit in (ended, archived):
        found = session.scalar(select(HabitOccurrence).where(HabitOccurrence.habit_id == habit.id))
        assert found is None


def test_a_weekday_the_habit_is_not_due_is_skipped(session: Session) -> None:
    habit = _habit(session, weekdays=[5, 6])  # Friday, Saturday

    missed = habits.rollover_misses(ACTOR, session, DAY)  # Monday
    session.commit()

    assert missed == []
    assert (
        session.scalar(select(HabitOccurrence).where(HabitOccurrence.habit_id == habit.id)) is None
    )


def test_a_habit_that_started_after_the_day_is_skipped(session: Session) -> None:
    habit = _habit(session, active_from=date(2026, 12, 15))

    assert habits.rollover_misses(ACTOR, session, DAY) == []
    session.commit()
    assert (
        session.scalar(select(HabitOccurrence).where(HabitOccurrence.habit_id == habit.id)) is None
    )


def test_running_twice_changes_nothing_the_second_time(session: Session) -> None:
    habit = _habit(session, streak_current=5)
    _occurrence(session, habit, "scheduled")

    first = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()
    after_first = _row(session, habit).decided_at
    second = habits.rollover_misses(ACTOR, session, DAY)
    session.commit()

    assert first == [habit.id]
    assert second == []
    assert _row(session, habit).decided_at == after_first
    session.refresh(habit)
    assert habit.streak_current == 0
    logs = session.scalars(select(EngineLog).where(EngineLog.subject_id == habit.id)).all()
    assert len(logs) == 1
    entries = session.scalars(
        select(Activity).where(Activity.entity_id == habit.id, Activity.kind == "missed")
    ).all()
    assert len(entries) == 1
