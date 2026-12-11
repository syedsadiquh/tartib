from __future__ import annotations

from dataclasses import replace
from datetime import date, time, timedelta
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine.fixed import place_frozen, place_meetings, place_pinned
from scheduler.engine.habits import place_habits
from scheduler.engine.prayers import place_prayers
from scheduler.engine.rules import RuleCode
from scheduler.engine.shrink import shrink_for
from scheduler.engine.state import State
from scheduler.engine.tasks import _free_intervals, place_tasks
from scheduler.engine.types import CurrentBlock


def _builder(
    now: str = "2026-11-27 05:00", *, days: int = 1, **settings_overrides: object
) -> InputBuilder:
    return InputBuilder(
        now=at(now),
        engine_settings=settings(planning_window_days=days, **settings_overrides),
    )


def _task(builder: InputBuilder, task_id: int = 1, **overrides: object) -> UUID:
    task_uuid = UUID(int=task_id)
    builder.task(id=task_uuid, **overrides)
    return task_uuid


def _run(builder: InputBuilder, *, hints: tuple[CurrentBlock, ...] = ()) -> State:
    state = State(replace(builder.build(), hints=hints))
    place_frozen(state)
    place_meetings(state)
    place_pinned(state)
    place_prayers(state)
    place_habits(state)
    place_tasks(state)
    return state


def _task_blocks(state: State, task_id: UUID):
    return [
        block
        for block in state.planned_blocks
        if block.ref_type == "task" and block.ref_id == task_id
    ]


def test_high_effort_task_stays_out_of_weekday_office_hours() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60, effort_key="high")

    state = _run(builder)

    for block in _task_blocks(state, task_id):
        assert block.end <= at("2026-11-27 10:00") or block.start >= at("2026-11-27 18:30")


def test_task_chunks_respect_effort_buffer_between_chunks() -> None:
    config = settings(
        planning_window_days=1,
        buffers_by_effort={"high": 15, "medium": 0, "low": 0},
        max_chunk_min=90,
    )
    builder = InputBuilder(now=at("2026-11-27 18:30"), engine_settings=config)
    task_id = _task(builder, remaining_min=180, effort_key="high")

    state = _run(builder)

    blocks = sorted(_task_blocks(state, task_id), key=lambda block: block.start)
    assert [(block.start, block.end) for block in blocks] == [
        (at("2026-11-27 18:30"), at("2026-11-27 20:00")),
        (at("2026-11-27 20:15"), at("2026-11-27 21:45")),
    ]


def test_deadline_first_places_latest_possible_slot_before_deadline() -> None:
    builder = _builder(
        "2026-11-27 18:30",
        placement_order="deadline_first",
    )
    task_id = _task(builder, remaining_min=60, deadline=at("2026-11-27 22:00"))

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert block.end == at("2026-11-27 22:00")
    assert block.rule == RuleCode.TASK_PLACED


def test_deadline_first_leaves_buffer_before_adjacent_meeting() -> None:
    builder = _builder(
        "2026-11-27 05:00",
        placement_order="deadline_first",
        buffers_by_effort={"high": 15, "medium": 0, "low": 0},
    )
    task_id = _task(builder, remaining_min=60, deadline=at("2026-11-27 09:00"), effort_key="high")
    builder.meeting(at("2026-11-27 09:00"), at("2026-11-27 09:15"))

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert block.end == at("2026-11-27 08:45")
    assert block.end + timedelta(minutes=15) == at("2026-11-27 09:00")


def test_valid_hint_keeps_previous_task_slot() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=120)
    hint = CurrentBlock(
        placement_id=UUID(int=100),
        ref_type="task",
        ref_id=task_id,
        group_key=f"task:{task_id}",
        block_kind="task_chunk",
        start=at("2026-11-27 08:00"),
        end=at("2026-11-27 09:00"),
        calendar_hint=None,
        title="Task",
    )

    state = _run(builder, hints=(hint,))

    assert any(
        block.start == hint.start and block.rule == RuleCode.TASK_KEPT_SLOT
        for block in _task_blocks(state, task_id)
    )


def test_hint_is_dropped_when_meeting_now_covers_it() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60)
    builder.meeting(at("2026-11-27 08:00"), at("2026-11-27 09:00"))
    hint = CurrentBlock(
        placement_id=UUID(int=100),
        ref_type="task",
        ref_id=task_id,
        group_key=f"task:{task_id}",
        block_kind="task_chunk",
        start=at("2026-11-27 08:00"),
        end=at("2026-11-27 09:00"),
        calendar_hint=None,
        title="Task",
    )

    state = _run(builder, hints=(hint,))

    assert all(block.rule != RuleCode.TASK_KEPT_SLOT for block in _task_blocks(state, task_id))
    assert all(block.start != hint.start for block in _task_blocks(state, task_id))


def test_dependency_task_starts_after_last_chunk_and_buffer() -> None:
    config = settings(
        planning_window_days=1,
        buffers_by_effort={"high": 15, "medium": 0, "low": 0},
    )
    builder = InputBuilder(now=at("2026-11-27 18:30"), engine_settings=config)
    first = _task(builder, 1, title="First", remaining_min=90, effort_key="high")
    second = _task(
        builder, 2, title="Second", remaining_min=60, depends_on=(first,), effort_key="high"
    )

    state = _run(builder)

    first_end = max(block.end for block in _task_blocks(state, first))
    second_start = min(block.start for block in _task_blocks(state, second))
    assert first_end == at("2026-11-27 20:00")
    assert second_start == at("2026-11-27 20:15")
    assert state.task_results[-1].status == "placed"


def test_unplaced_dependency_blocks_its_dependent() -> None:
    builder = _builder()
    first = _task(builder, 1, title="First", remaining_min=300, deadline=at("2026-11-27 08:00"))
    second = _task(builder, 2, title="Second", remaining_min=60, depends_on=(first,))

    state = _run(builder)

    assert any(
        result.task_id == first and result.status == "partial" for result in state.task_results
    )
    assert any(
        result.task_id == second and result.status == "blocked" for result in state.task_results
    )
    blocked = next(flag for flag in state.flags if flag.subject_id == second)
    assert blocked.code == RuleCode.TASK_BLOCKED_DEPENDENCY
    assert blocked.blocked_by == (first,)


def test_deferred_task_waits_until_deferred_date() -> None:
    builder = _builder(days=7)
    task_id = _task(builder, remaining_min=60, deferred_until=date(2026, 12, 3))

    state = _run(builder)

    blocks = _task_blocks(state, task_id)
    assert blocks
    assert all(block.start.date() >= date(2026, 12, 3) for block in blocks)


def test_twenty_minute_task_is_placed_whole_below_minimum() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=20)

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert (block.end - block.start).total_seconds() == 20 * 60
    assert state.task_results[-1].status == "placed"


def test_partial_task_places_available_three_hours_and_flags_shortfall() -> None:
    builder = _builder(buffers_by_effort={"high": 0, "medium": 0, "low": 0})
    task_id = _task(builder, remaining_min=210)
    builder.meeting(at("2026-11-27 08:00"), at("2026-11-27 23:00"))

    state = _run(builder)

    blocks = _task_blocks(state, task_id)
    assert sum((block.end - block.start).total_seconds() for block in blocks) == 180 * 60
    flag = next(flag for flag in state.flags if flag.subject_id == task_id)
    assert flag.code == RuleCode.TASK_PARTIAL_FLAGGED
    assert flag.short_min == 30


def test_atomic_task_is_left_unplaced_when_only_short_gaps_fit() -> None:
    builder = _builder()
    task_id = _task(
        builder, remaining_min=105, split_behaviour="atomic", deadline=at("2026-11-27 09:00")
    )
    builder.meeting(at("2026-11-27 05:00"), at("2026-11-27 07:30"))

    state = _run(builder)

    assert _task_blocks(state, task_id) == []
    assert (
        next(flag for flag in state.flags if flag.subject_id == task_id).code
        == RuleCode.TASK_ATOMIC_NO_FIT
    )


def test_overdue_remainder_is_placed_as_overflow_and_keeps_flag() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60, deadline=at("2026-11-26 23:59"))

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert block.meta["overflow"] is True
    assert block.rule == RuleCode.TASK_OVERFLOW
    flag = next(flag for flag in state.flags if flag.subject_id == task_id)
    assert flag.code == RuleCode.TASK_NO_SLOT
    assert "deadline already passed" in flag.detail


def test_high_estimate_is_rounded_up_to_grid() -> None:
    builder = _builder(slot_granularity_min=15)
    task_id = _task(builder, remaining_min=50)

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert (block.end - block.start).total_seconds() == 60 * 60


def test_frozen_running_chunk_reduces_remaining_need() -> None:
    builder = _builder("2026-11-27 10:30")
    task_id = _task(builder, remaining_min=120)
    builder.frozen(
        at("2026-11-27 09:00"),
        at("2026-11-27 11:00"),
        ref_type="task",
        ref_id=task_id,
        block_kind="task_chunk",
    )

    state = _run(builder)

    result = next(result for result in state.task_results if result.task_id == task_id)
    assert result.status == "placed"
    assert result.placed_min == 120
    assert (
        sum((block.end - block.start).total_seconds() for block in _task_blocks(state, task_id))
        == 90 * 60
    )


def test_pinned_only_blocker_is_reported_with_placement_id() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60, deadline=at("2026-11-27 10:00"))
    placement_id = UUID(int=200)
    builder.pinned(
        at("2026-11-27 05:00"),
        at("2026-11-27 10:00"),
        ref_type="habit",
        ref_id=UUID(int=201),
        block_kind="habit",
        placement_id=placement_id,
        title="Pinned focus",
    )

    state = _run(builder)

    flag = next(flag for flag in state.flags if flag.subject_id == task_id)
    assert flag.code == RuleCode.TASK_BLOCKED_PINNED
    assert flag.blocked_by == (placement_id,)
    assert any(block.rule == RuleCode.TASK_OVERFLOW for block in _task_blocks(state, task_id))


def test_future_pinned_chunk_reduces_remaining_task_work() -> None:
    config = settings(
        planning_window_days=1,
        buffers_by_effort={"high": 15, "medium": 0, "low": 0},
    )
    builder = InputBuilder(now=at("2026-11-27 18:30"), engine_settings=config)
    task_id = _task(builder, remaining_min=120, effort_key="high")
    builder.pinned(
        at("2026-11-27 18:30"),
        at("2026-11-27 19:30"),
        ref_type="task",
        ref_id=task_id,
        block_kind="task_chunk",
        effort_key="high",
    )

    state = _run(builder)

    assert (
        sum((block.end - block.start).total_seconds() for block in _task_blocks(state, task_id))
        == 60 * 60
    )
    result = next(result for result in state.task_results if result.task_id == task_id)
    assert result.status == "placed"
    assert result.placed_min == 120


def test_pinned_work_that_covers_need_emits_no_duplicate_task_block() -> None:
    builder = _builder("2026-11-27 18:30")
    task_id = _task(builder, remaining_min=60)
    builder.pinned(
        at("2026-11-27 18:30"),
        at("2026-11-27 19:30"),
        ref_type="task",
        ref_id=task_id,
        block_kind="task_chunk",
        effort_key="medium",
    )

    state = _run(builder)

    assert _task_blocks(state, task_id) == []
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "placed"
    )


def test_completed_dependency_id_does_not_block_task_search() -> None:
    builder = _builder()
    completed = UUID(int=77)
    task_id = _task(builder, depends_on=(completed,), done_dependency_ids=frozenset({completed}))

    state = _run(builder)

    assert _task_blocks(state, task_id)
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "placed"
    )


def test_deadline_after_window_is_clamped_and_earlier_day_rule_is_used() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60, deadline=at("2026-12-05 12:00"))

    state = _run(builder)

    block = _task_blocks(state, task_id)[0]
    assert block.end <= at("2026-11-27 23:00")
    assert block.rule == RuleCode.TASK_PLACED_EARLIER_DAY


def test_multiple_valid_hints_keep_only_the_needed_chunks() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=120, effort_key="low")
    hints = tuple(
        CurrentBlock(
            placement_id=UUID(int=index + 100),
            ref_type="task",
            ref_id=task_id,
            group_key=f"task:{task_id}",
            block_kind="task_chunk",
            start=at(start),
            end=at(end),
            calendar_hint=None,
            title="Task",
        )
        for index, (start, end) in enumerate(
            [
                ("2026-11-27 08:00", "2026-11-27 09:00"),
                ("2026-11-27 09:15", "2026-11-27 10:15"),
                ("2026-11-27 10:30", "2026-11-27 11:30"),
            ]
        )
    )

    state = _run(builder, hints=hints)

    kept = [
        block for block in _task_blocks(state, task_id) if block.rule == RuleCode.TASK_KEPT_SLOT
    ]
    assert len(kept) == 2
    assert sum((block.end - block.start).total_seconds() for block in kept) == 120 * 60


def test_hint_with_wrong_kind_or_off_grid_time_is_not_kept() -> None:
    builder = _builder()
    task_id = _task(builder, remaining_min=60)
    hints = (
        CurrentBlock(
            placement_id=UUID(int=100),
            ref_type="task",
            ref_id=task_id,
            group_key=f"task:{task_id}",
            block_kind="habit",
            start=at("2026-11-27 07:00"),
            end=at("2026-11-27 08:00"),
            calendar_hint=None,
            title="Task",
        ),
        CurrentBlock(
            placement_id=UUID(int=101),
            ref_type="task",
            ref_id=task_id,
            group_key=f"task:{task_id}",
            block_kind="task_chunk",
            start=at("2026-11-27 08:02"),
            end=at("2026-11-27 09:02"),
            calendar_hint=None,
            title="Task",
        ),
    )

    state = _run(builder, hints=hints)

    assert all(block.rule != RuleCode.TASK_KEPT_SLOT for block in _task_blocks(state, task_id))


def test_subtask_units_are_consumed_as_whole_ordered_prefixes() -> None:
    builder = _builder(
        "2026-11-27 18:30",
        max_chunk_min=60,
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
    )
    task_id = _task(
        builder,
        remaining_min=120,
        effort_key="low",
        split_behaviour="subtasks",
        unit_minutes=(30, 30, 60),
    )

    state = _run(builder)

    assert (
        sum((block.end - block.start).total_seconds() for block in _task_blocks(state, task_id))
        == 120 * 60
    )
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "placed"
    )


def test_partial_flag_levers_include_skipping_a_habit_and_reducing_subtasks() -> None:
    builder = _builder(buffers_by_effort={"high": 0, "medium": 0, "low": 0})
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=120,
        min_min=120,
        not_before=time(5),
        not_after=time(7),
        ideal_time=time(5),
        compressible=False,
    )
    task_id = _task(
        builder,
        task_id=2,
        remaining_min=120,
        deadline=at("2026-11-27 08:00"),
        unit_minutes=(120,),
    )

    state = _run(builder)

    flag = next(flag for flag in state.flags if flag.subject_id == task_id)
    assert flag.code == RuleCode.TASK_PARTIAL_FLAGGED
    assert "skip_habit" in flag.levers
    assert "reduce_task" in flag.levers


def test_empty_task_search_bounds_return_no_free_intervals() -> None:
    builder = _builder()
    task_id = _task(builder)
    state = State(builder.build())
    task = next(task for task in state.inp.tasks if task.id == task_id)
    instant = at("2026-11-27 05:00")

    free = _free_intervals(state, task, instant.date(), instant, instant)

    assert list(free.iter()) == []


def test_deadline_task_minimally_shrinks_adjacent_habit_and_updates_flag() -> None:
    builder = _builder(
        "2026-11-27 05:00",
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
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
    task_id = _task(
        builder,
        remaining_min=45,
        deadline=at("2026-11-27 10:00"),
        effort_key="low",
    )

    state = _run(builder)

    habit = next(block for block in state.planned_blocks if block.ref_type == "habit")
    task = _task_blocks(state, task_id)[0]
    assert (habit.start, habit.end) == (at("2026-11-27 07:00"), at("2026-11-27 09:15"))
    assert (task.start, task.end) == (at("2026-11-27 09:15"), at("2026-11-27 10:00"))
    shrink = next(entry for entry in state.log if entry.rule == RuleCode.HABIT_SHRUNK_FOR_TASK)
    assert shrink.effect["gave_min"] == 45
    assert not any(flag.subject_id == task_id for flag in state.flags)
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "placed"
    )


def test_partial_deadline_task_reports_available_time_and_shrink_gain() -> None:
    builder = _builder(
        "2026-11-27 05:00",
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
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
    task_id = _task(
        builder,
        remaining_min=210,
        deadline=at("2026-11-27 11:00"),
        effort_key="low",
    )

    state = _run(builder)

    flag = next(flag for flag in state.flags if flag.subject_id == task_id)
    assert flag.available_before_shrink_min == 60
    assert flag.shrink_gained_min == 120
    assert flag.placed_min == 180
    assert flag.short_min == 30
    habit = next(block for block in state.planned_blocks if block.ref_type == "habit")
    assert (habit.end - habit.start).total_seconds() == 60 * 60
    assert any(
        entry.rule == RuleCode.HABIT_HELD_AT_FLOOR and entry.subject_id == habit.ref_id
        for entry in state.log
    )


def test_head_shrink_is_selected_when_it_places_a_larger_chunk() -> None:
    builder = _builder(
        "2026-11-27 05:00",
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
    )
    builder.meeting(at("2026-11-27 05:00"), at("2026-11-27 07:00"))
    builder.meeting(at("2026-11-27 11:00"), at("2026-11-27 12:00"))
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=180,
        min_min=60,
        not_before=time(8),
        not_after=time(11),
        ideal_time=time(8),
        compressible=True,
    )
    task_id = _task(
        builder,
        remaining_min=90,
        deadline=at("2026-11-27 11:00"),
        effort_key="low",
    )

    state = State(builder.build())
    place_frozen(state)
    place_meetings(state)
    place_habits(state)
    task = next(task for task in state.inp.tasks if task.id == task_id)
    earliest = at("2026-11-27 07:00")
    latest = at("2026-11-27 11:00")
    remaining = shrink_for(state, task, 90, [], earliest, latest)

    habit = next(block for block in state.planned_blocks if block.ref_type == "habit")
    assert remaining == 0
    assert (habit.start, habit.end) == (at("2026-11-27 08:30"), at("2026-11-27 11:00"))
    assert sorted((block.start, block.end) for block in _task_blocks(state, task_id)) == [
        (at("2026-11-27 07:00"), at("2026-11-27 08:30")),
    ]
    assert (
        next(entry for entry in state.log if entry.rule == RuleCode.HABIT_SHRUNK_FOR_TASK).effect[
            "side"
        ]
        == "head"
    )


def test_hard_habit_is_held_and_reported_as_a_blocker() -> None:
    builder = _builder("2026-11-27 05:00")
    builder.meeting(at("2026-11-27 05:00"), at("2026-11-27 07:00"))
    builder.habit(
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=180,
        min_min=60,
        not_before=time(7),
        not_after=time(10),
        ideal_time=time(7),
        compressible=False,
    )
    task_id = _task(
        builder,
        remaining_min=45,
        deadline=at("2026-11-27 10:00"),
        effort_key="low",
    )

    state = _run(builder)

    habit = next(block for block in state.planned_blocks if block.ref_type == "habit")
    assert habit.end == at("2026-11-27 10:00")
    assert any(
        entry.rule == RuleCode.HABIT_HARD_NOT_COMPRESSED and entry.subject_id == habit.ref_id
        for entry in state.log
    )
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "partial"
    )


def test_task_without_deadline_does_not_shrink_a_habit() -> None:
    builder = _builder("2026-11-27 05:00")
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
    task_id = _task(builder, remaining_min=45, effort_key="low")

    state = _run(builder)

    habit = next(block for block in state.planned_blocks if block.ref_type == "habit")
    assert habit.end == at("2026-11-27 10:00")
    assert not any(entry.rule == RuleCode.HABIT_SHRUNK_FOR_TASK for entry in state.log)
    assert (
        next(result for result in state.task_results if result.task_id == task_id).status
        == "placed"
    )
