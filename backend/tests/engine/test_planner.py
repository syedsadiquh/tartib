from __future__ import annotations

from dataclasses import replace
from datetime import time
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import plan
from scheduler.engine.flags import collect_flags
from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State
from scheduler.engine.types import Flag


def _dhuhr(builder: InputBuilder, **overrides: object) -> UUID:
    values: dict[str, object] = {
        "name": "dhuhr",
        "anchor": at("2026-11-27 13:00"),
        "window_start": at("2026-11-27 12:30"),
        "window_end": at("2026-11-27 14:30"),
    }
    values.update(overrides)
    builder.prayer(**values)
    return UUID(int=1)


def test_pinned_overlap_with_prayer_is_flagged_while_prayer_is_planned() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    prayer_id = _dhuhr(builder)
    builder.pinned(
        at("2026-11-27 13:00"),
        at("2026-11-27 13:30"),
        placement_id=UUID(int=90),
        ref_id=UUID(int=91),
        title="Pinned work",
    )

    output = plan(builder.build())

    conflict = next(flag for flag in output.flags if flag.code == RuleCode.PINNED_CONFLICT)
    assert conflict.subject_id == UUID(int=90)
    assert conflict.blocked_by == (prayer_id,)
    assert any(
        block.ref_id == prayer_id and block.block_kind == "prayer" for block in output.blocks
    )
    assert all(block.ref_id != UUID(int=91) for block in output.blocks)


def test_a9_pinned_future_work_reduces_need_without_creating_duplicate_chunk() -> None:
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

    output = plan(builder.build())

    assert not any(block.ref_type == "task" and block.ref_id == task_id for block in output.blocks)
    assert next(result for result in output.tasks if result.task_id == task_id).status == "placed"
    assert any(entry.rule == RuleCode.PINNED_LEFT_ALONE for entry in output.log)


def test_default_order_places_all_categories_and_returns_stable_block_order() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    _dhuhr(builder)
    builder.meeting(at("2026-11-27 15:00"), at("2026-11-27 15:30"), summary="Class")
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=30,
        min_min=30,
        not_before=time(16),
        not_after=time(17),
        ideal_time=time(16),
        compressible=False,
    )
    builder.task(title="Study", remaining_min=30, effort_key="low")

    output = plan(builder.build())

    assert any(block.ref_type == "prayer" for block in output.blocks)
    assert any(block.ref_type == "habit" for block in output.blocks)
    assert any(block.ref_type == "task" for block in output.blocks)
    assert tuple(output.blocks) == tuple(
        sorted(output.blocks, key=lambda block: (block.start, block.group_key))
    )


def test_reordered_habit_precedence_keeps_habit_slot_and_shifts_dhuhr() -> None:
    config = settings()
    reordered = (
        "meetings",
        "habits",
        "prayers",
        "office_hours",
        "pinned",
        "tasks",
        "backlog",
    )
    builder = InputBuilder(
        now=at("2026-11-27 05:00"), engine_settings=replace(config, precedence=reordered)
    )
    prayer_id = _dhuhr(builder)
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=60,
        min_min=60,
        not_before=time(12),
        not_after=time(14),
        ideal_time=time(12, 30),
        compressible=False,
    )

    output = plan(builder.build())

    habit = next(block for block in output.blocks if block.ref_type == "habit")
    prayer = next(block for block in output.blocks if block.ref_id == prayer_id)
    assert habit.start == at("2026-11-27 12:30")
    assert prayer.start >= habit.end
    assert prayer.rule == RuleCode.PRAYER_SHIFTED


def test_office_hours_below_tasks_allows_high_effort_task_inside_office() -> None:
    config = settings()
    precedence = (
        "meetings",
        "prayers",
        "office_hours",
        "pinned",
        "habits",
        "tasks",
        "backlog",
    )
    precedence = tuple(
        "tasks" if key == "office_hours" else "office_hours" if key == "tasks" else key
        for key in precedence
    )
    builder = InputBuilder(
        now=at("2026-11-27 12:00"), engine_settings=replace(config, precedence=precedence)
    )
    task_id = UUID(int=1)
    builder.task(id=task_id, title="Deep work", remaining_min=60, effort_key="high")

    output = plan(builder.build())

    task = next(block for block in output.blocks if block.ref_id == task_id)
    assert task.start == at("2026-11-27 12:00")
    assert task.start.time() >= time(10) and task.end.time() <= time(18, 30)


def test_settings_control_task_minimum_chunk_and_effort_buffer() -> None:
    config = settings(
        min_chunk_min=60,
        max_chunk_min=60,
        buffers_by_effort={"high": 30, "medium": 0, "low": 0},
    )
    builder = InputBuilder(now=at("2026-11-27 18:30"), engine_settings=config)
    task_id = UUID(int=1)
    builder.task(id=task_id, title="Deep work", remaining_min=120, effort_key="high")

    output = plan(builder.build())

    blocks = sorted(
        (block for block in output.blocks if block.ref_id == task_id), key=lambda block: block.start
    )
    assert [(block.start, block.end) for block in blocks] == [
        (at("2026-11-27 18:30"), at("2026-11-27 19:30")),
        (at("2026-11-27 20:00"), at("2026-11-27 21:00")),
    ]
    assert any(reason.startswith("Min chunk 60m") for reason in blocks[0].why)
    assert any(reason == "Buffer 30m after High work" for reason in blocks[0].why)
    assert any(
        reason.startswith("High effort → kept out of office hours") for reason in blocks[0].why
    )


def test_flag_collection_deduplicates_by_code_and_subject_and_sorts() -> None:
    state = State(InputBuilder().build())
    first = Flag(
        code=RuleCode.TASK_NO_SLOT,
        subject_type="task",
        subject_id=UUID(int=2),
        title="Second",
        detail="Could not place",
    )
    duplicate = replace(first, detail="Duplicate detail")
    earlier = replace(first, subject_id=UUID(int=1), title="First")
    state.flags.extend((first, duplicate, earlier))

    flags = collect_flags(state)

    assert [flag.subject_id for flag in flags] == [UUID(int=1), UUID(int=2)]
    assert flags[1] == first
