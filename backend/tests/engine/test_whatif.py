from __future__ import annotations

from dataclasses import replace
from datetime import date, time
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import what_if
from scheduler.engine.planner import plan
from scheduler.engine.rules import RuleCode
from scheduler.engine.types import OccurrenceIn


def test_skipping_habit_reports_new_task_chunk_and_cleared_flag() -> None:
    engine_settings = settings(
        planning_window_days=1,
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
    )
    engine_settings = replace(
        engine_settings,
        day_rules={
            **engine_settings.day_rules,
            5: replace(engine_settings.day_rules[5], latest_block_end=time(11)),
        },
    )
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=engine_settings,
    )
    builder.meeting(at("2026-11-27 05:00"), at("2026-11-27 07:00"))
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=180,
        min_min=60,
        not_before=time(7),
        not_after=time(10),
        ideal_time=time(7),
        compressible=True,
    )
    builder.task(
        title="Study",
        remaining_min=210,
        priority_rank=3,
        deadline=at("2026-11-27 11:00"),
        effort_key="low",
    )
    base_inp = builder.build()
    base_out = plan(base_inp)
    habit = base_inp.habits[0]
    occurrence = OccurrenceIn(date=date(2026, 11, 27), state="skipped", occurrence_id=UUID(int=900))

    result = what_if(
        base_inp,
        base_out,
        lambda inp: replace(
            inp,
            habits=(replace(habit, occurrences={occurrence.date: occurrence}),),
        ),
    )

    task_gain = result.gains[0]
    assert task_gain.placed_min_before == 180
    assert task_gain.placed_min_after == 210
    assert task_gain.first_new_chunk_start == at("2026-11-27 07:00")
    assert any(flag.code == RuleCode.TASK_PARTIAL_FLAGGED for flag in base_out.flags)
    assert any(flag.code == RuleCode.TASK_PARTIAL_FLAGGED for flag in result.flags_cleared)
    assert not result.flags_added
    assert result.summary == "Study gains 30m; new chunk starts Fri 07:00"


def test_what_if_with_no_placement_change_has_useful_summary() -> None:
    inp = InputBuilder().build()
    result = what_if(inp, plan(inp), lambda value: value)

    assert result.gains == ()
    assert result.flags_cleared == ()
    assert result.flags_added == ()
    assert result.freed == ()
    assert result.summary == "No task placement changed"
