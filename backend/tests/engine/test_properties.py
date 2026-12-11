from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta
from uuid import UUID

from hypothesis import given
from hypothesis import settings as hypothesis_settings
from hypothesis import strategies as st
from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import plan
from scheduler.engine.types import CurrentBlock, PlanInput, PlanOutput


@st.composite
def plan_inputs(draw: st.DrawFn) -> PlanInput:
    """Small, varied single-user weeks for deterministic planner properties."""
    now = at("2026-11-27 05:00")
    builder = InputBuilder(
        now=now,
        engine_settings=settings(
            planning_window_days=3,
            buffers_by_effort={"high": 0, "medium": 0, "low": 0},
        ),
    )
    meeting_count = draw(st.integers(min_value=0, max_value=6))
    for index in range(meeting_count):
        hour = draw(st.integers(min_value=6, max_value=17))
        duration = draw(st.sampled_from((30, 45, 60, 90, 120)))
        start = now.replace(hour=hour, minute=0)
        builder.meeting(
            start,
            start + timedelta(minutes=duration),
            id=f"meeting-{index}",
        )

    habit_count = draw(st.integers(min_value=0, max_value=5))
    for index in range(habit_count):
        ideal = draw(st.sampled_from((30, 45, 60, 90, 120, 180)))
        minimum = draw(st.integers(min_value=15, max_value=ideal))
        not_before_hour = draw(st.integers(min_value=6, max_value=12))
        not_after_hour = draw(st.integers(min_value=not_before_hour + 1, max_value=22))
        builder.habit(
            name=f"Habit {index}",
            weekdays=frozenset({now.isoweekday()}),
            ideal_min=ideal,
            min_min=minimum,
            not_before=time(not_before_hour),
            not_after=time(not_after_hour),
            ideal_time=time(not_before_hour),
            compressible=minimum < ideal,
        )

    task_count = draw(st.integers(min_value=0, max_value=12))
    for index in range(task_count):
        deadline_day = draw(st.integers(min_value=0, max_value=2))
        deadline_hour = draw(st.integers(min_value=9, max_value=23))
        builder.task(
            title=f"Task {index}",
            remaining_min=draw(st.integers(min_value=2, max_value=16)) * 15,
            priority_rank=draw(st.integers(min_value=1, max_value=5)),
            effort_key=draw(st.sampled_from(("low", "medium", "high"))),
            deadline=datetime.combine(
                now.date() + timedelta(days=deadline_day),
                time(deadline_hour),
                tzinfo=now.tzinfo,
            ),
        )
    return builder.build()


@given(plan_inputs())
@hypothesis_settings(max_examples=30, deadline=None)
def test_generated_plans_are_deterministic_idempotent_and_complete(inp: PlanInput) -> None:
    first = plan(inp)
    second = plan(inp)
    assert first == second

    habit_inputs = {habit.id: habit for habit in inp.habits}
    for result in first.habits:
        if result.planned_min is not None:
            habit = habit_inputs[result.habit_id]
            assert habit.min_min <= result.planned_min <= habit.ideal_min

    task_inputs = {task.id: task for task in inp.tasks}
    for result in first.tasks:
        if result.status in {"placed", "partial"}:
            task_flag = next(
                (
                    flag
                    for flag in first.flags
                    if flag.subject_id == result.task_id
                    and flag.needed_min is not None
                    and flag.placed_min is not None
                    and flag.short_min is not None
                ),
                None,
            )
            if task_flag is not None:
                assert (
                    task_flag.placed_min + task_flag.short_min
                    == task_inputs[result.task_id].remaining_min
                )
                assert result.placed_min >= task_flag.placed_min
            else:
                assert result.placed_min == task_inputs[result.task_id].remaining_min
                assert result.short_min == 0

    task_blocks = [block for block in first.blocks if block.ref_type == "task"]
    hints = tuple(
        CurrentBlock(
            placement_id=UUID(int=10_000 + index),
            ref_type=block.ref_type,
            ref_id=block.ref_id,
            group_key=block.group_key,
            block_kind=block.block_kind,
            start=block.start,
            end=block.end,
            calendar_hint=None,
            title=block.title,
        )
        for index, block in enumerate(task_blocks)
    )
    replay = plan(replace(inp, hints=hints))

    def task_signature(output: PlanOutput) -> tuple[tuple[UUID, datetime, datetime], ...]:
        return tuple(
            (block.ref_id, block.start, block.end)
            for block in output.blocks
            if block.ref_type == "task"
        )

    assert task_signature(replay) == task_signature(first)


def test_generated_empty_day_keeps_all_output_intervals_aware_and_positive() -> None:
    output = plan(InputBuilder().build())

    assert all(block.start.tzinfo is not None for block in output.blocks)
    assert all(block.end > block.start for block in output.blocks)
