from __future__ import annotations

from dataclasses import replace
from datetime import date, time, timedelta

from tests.fixtures.engine_builders import InputBuilder, at

from scheduler.engine.frames import build_frames, task_allowed
from scheduler.engine.types import DayOverride, Interval


def test_day_override_extends_latest_block_end() -> None:
    monday = date(2026, 11, 30)
    inp = replace(
        InputBuilder().now(at("2026-11-27 13:00")).build(),
        day_overrides=(DayOverride(monday, None, time(23, 30)),),
    )

    frames = build_frames(inp)

    assert frames.frame_for(monday).end == at("2026-11-30 23:30")


def test_saturday_has_no_office_interval() -> None:
    saturday = date(2026, 11, 28)
    frames = build_frames(InputBuilder().now(at("2026-11-27 13:00")).build())

    assert frames.office_for(saturday) is None


def test_window_has_exactly_configured_number_of_local_days() -> None:
    inp = InputBuilder().now(at("2026-11-27 23:58")).build()

    frames = build_frames(inp)

    assert len(frames.days) == inp.settings.planning_window_days
    assert frames.days[0] == date(2026, 11, 27)
    assert frames.days[-1] == frames.days[0] + timedelta(days=inp.settings.planning_window_days - 1)
    assert frames.window_start == at("2026-11-28 00:00")
    assert frames.window_end == frames.frame_for(frames.days[-1]).end


def test_high_effort_task_excludes_monday_office_hours_but_not_saturday() -> None:
    inp = InputBuilder().now(at("2026-11-27 05:00")).build()
    frames = build_frames(inp)

    monday_allowed = list(task_allowed(inp, frames, date(2026, 11, 30), "high").iter())
    saturday_allowed = list(task_allowed(inp, frames, date(2026, 11, 28), "high").iter())

    assert monday_allowed == [
        Interval(at("2026-11-30 05:00"), at("2026-11-30 10:00")),
        Interval(at("2026-11-30 18:30"), at("2026-11-30 23:00")),
    ]
    assert saturday_allowed == [frames.frame_for(date(2026, 11, 28))]
