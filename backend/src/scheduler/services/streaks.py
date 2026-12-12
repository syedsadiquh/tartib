"""Streak bookkeeping for habit occurrences (HAB-7, HAB-9, HAB-10).

Every rule about streaks lives here so the log, skip, miss and reactivate paths cannot drift
apart. Counting is per *occurrence*, never per calendar day (HAB-7), which is why the skip
counter lives on the habit and not on a date.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

from scheduler.models import Habit, HabitOccurrence

DECIDED_STATES = frozenset({"done", "skipped", "missed"})


def on_done(habit: Habit, occurrence: HabitOccurrence, decided_at: datetime) -> None:
    """Logging resets the skip counter and extends the streak (HAB-7)."""
    occurrence.state = "done"
    occurrence.decided_at = decided_at
    habit.consecutive_skips = 0
    habit.streak_current += 1
    habit.streak_best = max(habit.streak_best, habit.streak_current)


def on_skip(
    habit: Habit,
    occurrence: HabitOccurrence,
    threshold: int,
    decided_at: datetime,
) -> bool:
    """Count one skipped occurrence; return True when it ends the habit and the streak."""
    occurrence.state = "skipped"
    occurrence.decided_at = decided_at
    habit.consecutive_skips += 1
    if habit.consecutive_skips < threshold:
        return False
    habit.streak_current = 0
    habit.state = "ended"
    habit.ended_at = decided_at
    return True


def on_missed(habit: Habit, occurrence: HabitOccurrence, decided_at: datetime) -> None:
    """A passed, undecided occurrence breaks the streak at once (HAB-9, D-17)."""
    occurrence.state = "missed"
    occurrence.decided_at = decided_at
    habit.streak_current = 0


def recompute(
    habit: Habit,
    occurrences: Iterable[HabitOccurrence],
    threshold: int,
) -> tuple[int, date | None]:
    """Replay decided occurrences in date order and return `(streak, ended_on)`.

    The replay starts at the habit's `active_from` boundary so a reactivated habit keeps its old
    history without inheriting the old streak (HAB-10). It reports the date that ended the streak
    instead of inventing a timestamp, and never clears an `ended_at` already on the row.
    """
    ordered = sorted(
        (
            occurrence
            for occurrence in occurrences
            if occurrence.state in DECIDED_STATES and occurrence.date >= habit.active_from
        ),
        key=lambda occurrence: (occurrence.date, occurrence.id),
    )
    streak = 0
    skips = 0
    best = habit.streak_best
    ended_on = None
    for occurrence in ordered:
        if occurrence.state == "done":
            skips = 0
            streak += 1
            best = max(best, streak)
        elif occurrence.state == "skipped":
            skips += 1
            if skips >= threshold:
                streak = 0
                skips = 0
                ended_on = occurrence.date
        else:
            streak = 0
    habit.streak_current = streak
    habit.streak_best = best
    habit.consecutive_skips = skips
    return streak, ended_on
