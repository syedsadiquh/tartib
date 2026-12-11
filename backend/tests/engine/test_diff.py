from __future__ import annotations

from dataclasses import replace
from datetime import date
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine import diff, plan
from scheduler.engine.rules import RuleCode
from scheduler.engine.types import (
    CurrentBlock,
    Flag,
    Interval,
    PlannedBlock,
    PlanOutput,
)


def _planned(
    ref_id: UUID,
    start: str,
    end: str,
    *,
    group_key: str | None = None,
    ref_type: str = "task",
    block_kind: str = "task_chunk",
    meta: dict[str, object] | None = None,
    rule: RuleCode | None = None,
) -> PlannedBlock:
    return PlannedBlock(
        group_key=group_key or f"{ref_type}:{ref_id}",
        block_kind=block_kind,
        ref_type=ref_type,
        ref_id=ref_id,
        occurrence_date=date(2026, 11, 27) if ref_type == "habit" else None,
        start=at(start),
        end=at(end),
        title="Reading" if ref_type == "habit" else "Task",
        rule=rule or (RuleCode.HABIT_PLACED if ref_type == "habit" else RuleCode.TASK_PLACED),
        why=("Placed in free calendar time",),
        meta=meta or {},
    )


def _current(block: PlannedBlock, placement_id: int = 100) -> CurrentBlock:
    return CurrentBlock(
        placement_id=UUID(int=placement_id),
        ref_type=block.ref_type,
        ref_id=block.ref_id,
        group_key=block.group_key,
        block_kind=block.block_kind,
        start=block.start,
        end=block.end,
        calendar_hint=None,
        title=block.title,
    )


def _output(*blocks: PlannedBlock, flags: tuple[Flag, ...] = ()) -> PlanOutput:
    return PlanOutput(blocks=blocks, flags=flags, log=(), tasks=(), habits=(), prayers=())


def _task_input(*, now: str = "2026-11-27 05:00", config=None):
    builder = InputBuilder(now=at(now), engine_settings=config or settings(planning_window_days=3))
    task_id = UUID(int=1)
    builder.task(id=task_id, title="Task", remaining_min=60)
    return builder.build(), task_id


def test_exact_match_produces_no_change() -> None:
    inp, task_id = _task_input()
    planned = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")

    assert diff([_current(planned)], _output(planned), inp) == []


def test_same_day_move_is_safe_and_has_deterministic_id() -> None:
    inp, task_id = _task_input()
    old = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")
    new = _planned(task_id, "2026-11-27 10:00", "2026-11-27 11:00")

    first = diff([_current(old)], _output(new), inp)
    second = diff([_current(old)], _output(new), inp)

    assert first == second
    assert first[0].kind == "move"
    assert first[0].classification == "safe"
    assert first[0].delta_min == 120
    assert first[0].id.startswith("c_")


def test_cross_day_move_asks_by_default() -> None:
    inp, task_id = _task_input()
    old = _planned(task_id, "2026-11-27 20:00", "2026-11-27 21:00")
    new = _planned(task_id, "2026-11-28 20:00", "2026-11-28 21:00")

    change = diff([_current(old)], _output(new), inp)[0]

    assert change.kind == "move"
    assert change.cross_day
    assert change.classification == "ask"


def test_cross_day_move_is_safe_when_setting_allows_it() -> None:
    config = settings(ask_before_cross_day_moves=False)
    inp, task_id = _task_input(config=config)
    old = _planned(task_id, "2026-11-27 20:00", "2026-11-27 21:00")
    new = _planned(task_id, "2026-11-28 20:00", "2026-11-28 21:00")

    assert diff([_current(old)], _output(new), inp)[0].classification == "safe"


def test_task_resize_asks_and_prayer_drift_move_asks() -> None:
    inp, task_id = _task_input()
    old_task = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")
    shorter_task = _planned(task_id, "2026-11-27 08:00", "2026-11-27 08:30")
    task_change = diff([_current(old_task)], _output(shorter_task), inp)[0]
    prayer_id = UUID(int=20)
    old_prayer = _planned(
        prayer_id,
        "2026-11-27 13:00",
        "2026-11-27 13:30",
        group_key="prayer:2026-11-27:dhuhr",
        ref_type="prayer",
        block_kind="prayer",
    )
    drifted_prayer = replace(
        old_prayer,
        start=at("2026-11-27 13:05"),
        end=at("2026-11-27 13:35"),
        rule=RuleCode.PRAYER_SHIFTED,
        meta={"drift": True},
    )
    prayer_change = diff([_current(old_prayer, 120)], _output(drifted_prayer), inp)[0]

    assert task_change.kind == "resize"
    assert task_change.classification == "ask"
    assert prayer_change.kind == "move"
    assert prayer_change.classification == "ask"


def test_habit_resize_is_safe() -> None:
    inp = InputBuilder(now=at("2026-11-27 05:00")).build()
    old = _planned(
        UUID(int=1),
        "2026-11-27 08:00",
        "2026-11-27 09:00",
        group_key="habit:1:2026-11-27",
        ref_type="habit",
        block_kind="habit",
    )
    new = _planned(
        UUID(int=1),
        "2026-11-27 08:00",
        "2026-11-27 08:45",
        group_key="habit:1:2026-11-27",
        ref_type="habit",
        block_kind="habit",
    )

    change = diff([_current(old)], _output(new), inp)[0]

    assert change.kind == "resize"
    assert change.classification == "safe"
    assert change.delta_min == -15


def test_create_inside_released_interval_is_safe_even_if_task_is_flagged() -> None:
    inp, task_id = _task_input()
    target = _planned(task_id, "2026-11-27 05:30", "2026-11-27 06:30")
    inp = replace(inp, released=(Interval(at("2026-11-27 05:00"), at("2026-11-27 07:00")),))
    flag = Flag(
        code=RuleCode.TASK_NO_SLOT,
        subject_type="task",
        subject_id=task_id,
        title="Task",
        detail="Could not place",
    )

    change = diff([], _output(target, flags=(flag,)), inp)[0]

    assert change.kind == "create"
    assert change.classification == "safe"


def test_future_create_at_lead_time_is_safe() -> None:
    inp, task_id = _task_input()
    target = _planned(task_id, "2026-11-27 06:00", "2026-11-27 07:00")

    assert diff([], _output(target), inp)[0].classification == "safe"


def test_create_inside_lead_time_asks() -> None:
    inp, task_id = _task_input()
    target = _planned(task_id, "2026-11-27 05:30", "2026-11-27 06:30")

    assert diff([], _output(target), inp)[0].classification == "ask"


def test_create_for_task_whose_habit_was_shrunk_asks() -> None:
    inp, task_id = _task_input()
    habit = _planned(
        UUID(int=2),
        "2026-11-27 08:00",
        "2026-11-27 09:00",
        group_key="habit:2:2026-11-27",
        ref_type="habit",
        block_kind="habit",
        meta={"shrunk_for_task_id": str(task_id)},
    )
    target = _planned(task_id, "2026-11-27 09:00", "2026-11-27 10:00")

    assert diff([], _output(habit, target), inp)[1].classification == "ask"


def test_create_for_flagged_task_asks() -> None:
    inp, task_id = _task_input()
    target = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")
    flag = Flag(
        code=RuleCode.TASK_NO_SLOT,
        subject_type="task",
        subject_id=task_id,
        title="Task",
        detail="Could not place",
    )

    assert diff([], _output(target, flags=(flag,)), inp)[0].classification == "ask"


def test_auto_apply_creates_never_forces_ask() -> None:
    config = settings(auto_apply_creates="never")
    inp, task_id = _task_input(config=config)
    target = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")

    assert diff([], _output(target), inp)[0].classification == "ask"


def test_delete_of_closed_task_is_safe_and_has_delete_rule() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    task_id = UUID(int=1)
    builder.task(id=task_id, state="done", remaining_min=60)
    inp = builder.build()
    old = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")

    change = diff([_current(old)], _output(), inp)[0]

    assert change.kind == "delete"
    assert change.rule == RuleCode.PRECLEAN_SOURCE_CLOSED
    assert change.classification == "safe"
    assert change.delta_min == -60


def test_delete_of_open_task_asks() -> None:
    inp, task_id = _task_input()
    old = _planned(task_id, "2026-11-27 08:00", "2026-11-27 09:00")

    change = diff([_current(old)], _output(), inp)[0]

    assert change.rule == RuleCode.PRECLEAN_NO_LONGER_FITS
    assert change.classification == "ask"


def test_requires_are_transitive_and_close_over_vacated_intervals() -> None:
    inp, first_id = _task_input()
    second_id = UUID(int=2)
    third_id = UUID(int=3)
    old = [
        _planned(first_id, "2026-11-27 08:00", "2026-11-27 09:00"),
        _planned(second_id, "2026-11-27 09:00", "2026-11-27 10:00"),
        _planned(third_id, "2026-11-27 10:00", "2026-11-27 11:00"),
    ]
    new = [
        _planned(first_id, "2026-11-27 09:00", "2026-11-27 10:00"),
        _planned(second_id, "2026-11-27 10:00", "2026-11-27 11:00"),
        _planned(third_id, "2026-11-27 11:00", "2026-11-27 12:00"),
    ]

    changes = diff(
        [_current(block, index + 100) for index, block in enumerate(old)], _output(*new), inp
    )

    assert changes[0].requires == tuple(change.id for change in changes[1:])
    assert changes[1].requires == (changes[2].id,)


def test_diff_is_idempotent_after_materializing_plan_as_current_blocks() -> None:
    inp, _ = _task_input()
    first = plan(inp)
    current = [_current(block, index + 200) for index, block in enumerate(first.blocks)]
    next_input = replace(inp, hints=tuple(current))
    second = plan(next_input)

    assert diff(current, second, next_input) == []
