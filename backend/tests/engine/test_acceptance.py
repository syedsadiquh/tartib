from __future__ import annotations

from dataclasses import replace
from datetime import date, time
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import plan
from scheduler.engine.rules import RuleCode
from scheduler.engine.types import OccurrenceIn


def _run(builder: InputBuilder):
    return plan(builder.build())


def test_a1_prayer_shifts_after_meeting_with_transition_gap() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    prayer_id = UUID(int=1)
    builder.prayer(
        instance_id=prayer_id,
        name="dhuhr",
        anchor=at("2026-11-27 13:00"),
        window_start=at("2026-11-27 12:30"),
        window_end=at("2026-11-27 14:30"),
    )
    builder.meeting(at("2026-11-27 13:00"), at("2026-11-27 13:15"))

    output = _run(builder)

    prayer = next(block for block in output.blocks if block.ref_id == prayer_id)
    assert (prayer.start, prayer.end, prayer.rule) == (
        at("2026-11-27 13:20"),
        at("2026-11-27 13:50"),
        RuleCode.PRAYER_SHIFTED,
    )
    assert not any(block.block_kind == "qada" for block in output.blocks)


def test_a2_fully_booked_prayer_window_becomes_qada_after_isha() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"), engine_settings=settings(qada_gap_min=10))
    prayer_id = UUID(int=1)
    builder.prayer(
        instance_id=prayer_id,
        name="dhuhr",
        anchor=at("2026-11-27 13:00"),
        window_start=at("2026-11-27 12:30"),
        window_end=at("2026-11-27 14:30"),
    )
    builder.prayer(
        instance_id=UUID(int=2),
        name="isha",
        anchor=at("2026-11-27 20:00"),
        window_start=at("2026-11-27 19:30"),
        window_end=at("2026-11-27 21:00"),
    )
    builder.meeting(at("2026-11-27 12:00"), at("2026-11-27 15:00"))

    output = _run(builder)

    qada = next(block for block in output.blocks if block.ref_id == prayer_id)
    isha = next(block for block in output.blocks if block.ref_id == UUID(int=2))
    assert qada.block_kind == "qada"
    assert qada.start >= isha.end
    assert qada.rule == RuleCode.PRAYER_QADA


def test_a3_minimal_shrink_gives_up_only_the_task_shortfall() -> None:
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=settings(buffers_by_effort={"high": 0, "medium": 0, "low": 0}),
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
        remaining_min=45,
        priority_rank=3,
        deadline=at("2026-11-27 10:00"),
        effort_key="low",
    )

    output = _run(builder)

    habit = next(block for block in output.blocks if block.ref_type == "habit")
    assert (habit.end - habit.start).total_seconds() // 60 == 135
    shrink = next(entry for entry in output.log if entry.rule == RuleCode.HABIT_SHRUNK_FOR_TASK)
    assert shrink.effect["gave_min"] == 45


def test_a4_habit_shrinks_to_floor_and_task_keeps_a_visible_shortfall() -> None:
    config = settings(
        planning_window_days=1,
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
    )
    builder = InputBuilder(now=at("2026-11-27 05:00"), engine_settings=config)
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
    task_id = UUID(int=2)
    builder.task(
        id=task_id,
        title="Study",
        remaining_min=210,
        priority_rank=3,
        deadline=at("2026-11-27 11:00"),
        effort_key="low",
    )

    output = _run(builder)

    habit = next(block for block in output.blocks if block.ref_type == "habit")
    flag = next(flag for flag in output.flags if flag.subject_id == task_id)
    assert (habit.end - habit.start).total_seconds() // 60 == 60
    assert flag.code == RuleCode.TASK_PARTIAL_FLAGGED
    assert flag.short_min == 30


def test_a5_skipping_the_floor_habit_places_remainder_and_clears_flag() -> None:
    # The detailed counterfactual result (including its new chunk time) is covered in
    # test_whatif; this acceptance assertion verifies the second plan itself.
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=settings(
            planning_window_days=1,
            buffers_by_effort={"high": 0, "medium": 0, "low": 0},
        ),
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
    task_id = UUID(int=2)
    builder.task(
        id=task_id,
        remaining_min=210,
        priority_rank=3,
        deadline=at("2026-11-27 11:00"),
        effort_key="low",
    )
    inp = builder.build()
    habit = inp.habits[0]
    skipped = OccurrenceIn(date=date(2026, 11, 27), state="skipped", occurrence_id=UUID(int=900))
    skipped_inp = replace(inp, habits=(replace(habit, occurrences={skipped.date: skipped}),))

    output = plan(skipped_inp)

    assert not any(flag.subject_id == task_id for flag in output.flags)
    task_minutes = sum(
        int((block.end - block.start).total_seconds() // 60)
        for block in output.blocks
        if block.ref_type == "task" and block.ref_id == task_id
    )
    assert task_minutes == 210


def test_a9_pinned_task_time_is_never_duplicated_by_engine_placement() -> None:
    builder = InputBuilder(
        now=at("2026-11-24 05:00"), engine_settings=settings(planning_window_days=7)
    )
    task_id = UUID(int=1)
    builder.task(id=task_id, title="Pinned task", remaining_min=60)
    builder.pinned(
        at("2026-11-24 21:00"),
        at("2026-11-24 22:00"),
        ref_id=task_id,
        placement_id=UUID(int=99),
        title="Pinned task",
    )

    output = _run(builder)

    assert not any(block.ref_type == "task" and block.ref_id == task_id for block in output.blocks)
    assert next(result for result in output.tasks if result.task_id == task_id).status == "placed"
    assert any(entry.rule == RuleCode.PINNED_LEFT_ALONE for entry in output.log)
