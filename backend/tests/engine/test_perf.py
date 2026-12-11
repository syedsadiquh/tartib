from __future__ import annotations

from datetime import time, timedelta
from time import perf_counter

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import plan


def test_sixty_tasks_eight_habits_and_thirty_meetings_finish_under_half_second() -> None:
    now = at("2026-11-27 05:00")
    builder = InputBuilder(
        now=now,
        engine_settings=settings(
            planning_window_days=14,
            buffers_by_effort={"high": 0, "medium": 0, "low": 0},
        ),
    )
    for index in range(30):
        day = index % 14
        meeting = index // 14
        current_date = now.date() + timedelta(days=day)
        start = now.replace(
            year=current_date.year,
            month=current_date.month,
            day=current_date.day,
            hour=9 + meeting * 4,
        )
        builder.meeting(start, start + timedelta(minutes=45), id=f"meeting-{index}")

    for index in range(8):
        builder.habit(
            name=f"Habit {index}",
            weekdays=frozenset(range(1, 8)),
            ideal_min=45,
            min_min=30,
            not_before=time(6 + index),
            not_after=time(22),
            ideal_time=time(6 + index),
            compressible=True,
        )

    for index in range(60):
        deadline_day = index % 14
        deadline_date = now.date() + timedelta(days=deadline_day)
        builder.task(
            title=f"Task {index}",
            remaining_min=60 + (index % 5) * 15,
            priority_rank=index % 5 + 1,
            effort_key=("low", "medium", "high")[index % 3],
            deadline=now.replace(
                year=deadline_date.year,
                month=deadline_date.month,
                day=deadline_date.day,
                hour=22,
            ),
        )

    inp = builder.build()
    plan(inp)
    started = perf_counter()
    plan(inp)
    elapsed = perf_counter() - started

    assert elapsed < 0.5
