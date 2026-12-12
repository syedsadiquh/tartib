"""HAB-7/HAB-9/HAB-10 streak rules, replayed without a database."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from scheduler.models import Habit, HabitOccurrence
from scheduler.services import streaks

THRESHOLD = 3
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _habit(**overrides) -> Habit:
    values = {
        "user_id": uuid.UUID(int=1),
        "name": "Qur'an",
        "weekdays": [1, 2, 3, 4, 5, 6, 7],
        "ideal_min": 30,
        "min_min": 30,
        "not_before": datetime.min.time(),
        "not_after": datetime.max.time(),
        "priority_key": "medium",
        "compressible": False,
        "state": "active",
        "active_from": date(2026, 12, 1),
        "streak_current": 0,
        "streak_best": 0,
        "consecutive_skips": 0,
        "created_by": "user",
        "updated_by": "user",
    }
    values.update(overrides)
    return Habit(**values)


def _occurrence(habit: Habit, day: date, state: str = "scheduled") -> HabitOccurrence:
    return HabitOccurrence(habit_id=habit.id, date=day, state=state, planned_min=30)


def test_done_extends_the_streak_and_clears_skips() -> None:
    habit = _habit(streak_current=4, streak_best=4, consecutive_skips=2)
    occurrence = _occurrence(habit, date(2026, 12, 12))

    streaks.on_done(habit, occurrence, NOW)

    assert occurrence.state == "done"
    assert occurrence.decided_at == NOW
    assert habit.streak_current == 5
    assert habit.streak_best == 5
    assert habit.consecutive_skips == 0


def test_third_consecutive_skip_ends_the_habit() -> None:
    habit = _habit(streak_current=14, streak_best=14, consecutive_skips=2)
    occurrence = _occurrence(habit, date(2026, 12, 12))

    ended = streaks.on_skip(habit, occurrence, THRESHOLD, NOW)

    assert ended is True
    assert occurrence.state == "skipped"
    assert habit.streak_current == 0
    assert habit.streak_best == 14
    assert habit.state == "ended"
    assert habit.ended_at == NOW


def test_first_two_skips_hold_the_streak() -> None:
    habit = _habit(streak_current=14, streak_best=14, consecutive_skips=0)

    for offset in range(2):
        ended = streaks.on_skip(
            habit, _occurrence(habit, date(2026, 12, 12 + offset)), THRESHOLD, NOW
        )
        assert ended is False

    assert habit.streak_current == 14
    assert habit.consecutive_skips == 2
    assert habit.state == "active"


def test_missed_resets_the_streak_at_once() -> None:
    habit = _habit(streak_current=9, streak_best=12)
    occurrence = _occurrence(habit, date(2026, 12, 12))

    streaks.on_missed(habit, occurrence, NOW)

    assert occurrence.state == "missed"
    assert habit.streak_current == 0
    assert habit.streak_best == 12


def test_recompute_replays_in_date_order_from_active_from() -> None:
    habit = _habit(active_from=date(2026, 12, 1), streak_best=2)
    days = [
        (date(2026, 11, 28), "done"),  # before active_from: ignored
        (date(2026, 12, 1), "done"),
        (date(2026, 12, 2), "done"),
        (date(2026, 12, 3), "skipped"),
        (date(2026, 12, 4), "scheduled"),  # undecided: ignored
        (date(2026, 12, 5), "missed"),
    ]
    rows = [_occurrence(habit, day, state) for day, state in days]

    streak, ended_on = streaks.recompute(habit, rows, THRESHOLD)

    assert streak == 0
    assert ended_on is None
    assert habit.streak_current == 0
    assert habit.streak_best == 2
    assert habit.consecutive_skips == 1


def test_recompute_reports_the_date_that_ended_the_streak() -> None:
    habit = _habit(active_from=date(2026, 12, 1))
    days = [
        (date(2026, 12, 1), "done"),
        (date(2026, 12, 2), "skipped"),
        (date(2026, 12, 3), "skipped"),
        (date(2026, 12, 4), "skipped"),
        (date(2026, 12, 5), "done"),
    ]
    rows = [_occurrence(habit, day, state) for day, state in days]

    streak, ended_on = streaks.recompute(habit, rows, THRESHOLD)

    assert ended_on == date(2026, 12, 4)
    assert streak == 1
    assert habit.streak_current == 1
    assert habit.consecutive_skips == 0


def test_recompute_is_order_independent_for_the_same_day() -> None:
    habit = _habit(active_from=date(2026, 12, 1))
    first = _occurrence(habit, date(2026, 12, 12), "done")
    second = _occurrence(habit, date(2026, 12, 12), "done")

    streaks.recompute(habit, [second, first], THRESHOLD)

    assert habit.streak_current == 2
