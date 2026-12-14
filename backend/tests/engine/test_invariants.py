from __future__ import annotations

from uuid import UUID

import pytest
from tests.fixtures.engine_builders import InputBuilder, at

from scheduler.engine.invariants import EngineInvariantError, check
from scheduler.engine.rules import RuleCode
from scheduler.engine.types import (
    HabitResult,
    PlannedBlock,
    PlanOutput,
    PrayerResult,
    TaskResult,
)


def _block(
    start: str,
    end: str,
    *,
    ref_type: str = "task",
    ref_id: UUID | None = None,
    block_kind: str = "task_chunk",
    meta: dict[str, object] | None = None,
) -> PlannedBlock:
    source_id = ref_id or UUID(int=1)
    return PlannedBlock(
        group_key=f"{ref_type}:{source_id}",
        block_kind=block_kind,
        ref_type=ref_type,
        ref_id=source_id,
        occurrence_date=None,
        start=at(start),
        end=at(end),
        title=ref_type.title(),
        rule=RuleCode.TASK_PLACED if ref_type == "task" else RuleCode.PRAYER_PLACED,
        why=(),
        meta=meta or {},
    )


def _output(
    *blocks: PlannedBlock,
    tasks: tuple[TaskResult, ...] = (),
    habits: tuple[HabitResult, ...] = (),
    prayers: tuple[PrayerResult, ...] = (),
) -> PlanOutput:
    return PlanOutput(blocks=blocks, flags=(), log=(), tasks=tasks, habits=habits, prayers=prayers)


def test_output_blocks_cannot_overlap_each_other() -> None:
    inp = InputBuilder(now=at("2026-11-27 05:00")).build()
    output = _output(
        _block("2026-11-27 08:00", "2026-11-27 09:00"),
        _block("2026-11-27 08:30", "2026-11-27 09:30", ref_id=UUID(int=2)),
    )

    with pytest.raises(EngineInvariantError, match="INV_BLOCK_OVERLAP"):
        check(output, inp)


def test_output_block_cannot_overlap_frozen_work() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.frozen(at("2026-11-27 08:00"), at("2026-11-27 09:00"))
    inp = builder.build()
    output = _output(_block("2026-11-27 08:30", "2026-11-27 09:30"))

    with pytest.raises(EngineInvariantError, match="INV_FROZEN_OVERLAP"):
        check(output, inp)


def test_task_chunk_cannot_overlap_meeting() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60)
    builder.meeting(at("2026-11-27 08:00"), at("2026-11-27 09:00"))
    inp = builder.build()
    output = _output(_block("2026-11-27 08:00", "2026-11-27 09:00"))

    with pytest.raises(EngineInvariantError, match="INV_TASK_PROTECTED_OVERLAP"):
        check(output, inp)


def test_task_chunk_cannot_overlap_higher_ranked_pinned_block() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60)
    builder.pinned(
        at("2026-11-27 08:00"),
        at("2026-11-27 09:00"),
        ref_id=UUID(int=1),
        placement_id=UUID(int=2),
    )
    inp = builder.build()
    output = _output(
        _block("2026-11-27 08:00", "2026-11-27 09:00"),
        tasks=(TaskResult(UUID(int=1), "placed", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_PINNED_PRECEDENCE"):
        check(output, inp)


def test_task_chunk_cannot_be_shorter_than_configured_minimum() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60)
    inp = builder.build()
    output = _output(
        _block("2026-11-27 08:00", "2026-11-27 08:15"),
        tasks=(TaskResult(UUID(int=1), "partial", 15, 45),),
    )

    with pytest.raises(EngineInvariantError, match="INV_TASK_CHUNK_TOO_SHORT"):
        check(output, inp)


def test_high_effort_task_cannot_enter_office_when_gate_is_active() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60, effort_key="high")
    inp = builder.build()
    output = _output(
        _block("2026-11-27 12:00", "2026-11-27 13:00"),
        tasks=(TaskResult(UUID(int=1), "placed", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_OFFICE_GATE"):
        check(output, inp)


def test_non_overflow_task_chunk_must_end_by_its_deadline() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60, deadline=at("2026-11-27 14:00"))
    inp = builder.build()
    output = _output(
        _block("2026-11-27 13:30", "2026-11-27 14:30"),
        tasks=(TaskResult(UUID(int=1), "partial", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_TASK_AFTER_DEADLINE"):
        check(output, inp)


def test_habit_duration_must_stay_between_its_minimum_and_ideal() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.habit(id=UUID(int=1), ideal_min=60, min_min=30)
    inp = builder.build()
    output = _output(
        _block(
            "2026-11-27 08:00",
            "2026-11-27 08:15",
            ref_type="habit",
            block_kind="habit",
        ),
        habits=(HabitResult(UUID(int=1), at("2026-11-27 08:00").date(), 15, 45),),
    )

    with pytest.raises(EngineInvariantError, match="INV_HABIT_LENGTH"):
        check(output, inp)


def test_qada_must_start_after_isha_window_end_when_isha_is_unplaced() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    isha_id = UUID(int=1)
    qada_id = UUID(int=2)
    builder.prayer(
        instance_id=isha_id,
        name="isha",
        anchor=at("2026-11-27 20:00"),
        window_start=at("2026-11-27 19:30"),
        window_end=at("2026-11-27 20:30"),
    )
    builder.prayer(
        instance_id=qada_id,
        name="fajr",
        anchor=at("2026-11-27 05:15"),
        window_start=at("2026-11-27 05:05"),
        window_end=at("2026-11-27 06:05"),
        state="qada",
    )
    inp = builder.build()
    output = _output(
        _block(
            "2026-11-27 20:00",
            "2026-11-27 20:30",
            ref_type="prayer",
            ref_id=qada_id,
            block_kind="qada",
        )
    )

    with pytest.raises(EngineInvariantError, match="INV_QADA_BEFORE_ISHA"):
        check(output, inp)


def test_isha_qada_itself_is_measured_against_isha_window_end() -> None:
    """Isha missed and stacked as its own qada must not be compared to itself.

    The qada block carries isha's ref, so matching any prayer block for isha
    finds the qada itself and every isha qada starts before its own end.
    """
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    isha_id = UUID(int=1)
    builder.prayer(
        instance_id=isha_id,
        name="isha",
        anchor=at("2026-11-27 20:00"),
        window_start=at("2026-11-27 19:30"),
        window_end=at("2026-11-27 20:30"),
    )
    inp = builder.build()
    output = _output(
        _block(
            "2026-11-27 20:35",
            "2026-11-27 21:20",
            ref_type="prayer",
            ref_id=isha_id,
            block_kind="qada",
        )
    )

    check(output, inp)


def test_task_and_habit_boundaries_must_follow_the_slot_grid() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60)
    inp = builder.build()
    output = _output(
        _block("2026-11-27 08:02", "2026-11-27 09:02"),
        tasks=(TaskResult(UUID(int=1), "placed", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_BLOCK_OFF_GRID"):
        check(output, inp)


def test_every_active_task_must_have_exactly_one_result() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60)
    inp = builder.build()

    with pytest.raises(EngineInvariantError, match="INV_TASK_RESULT_MISSING"):
        check(_output(), inp)


def test_no_output_block_may_start_before_rounded_now() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:03"))
    builder.task(id=UUID(int=1), remaining_min=60)
    inp = builder.build()
    output = _output(
        _block("2026-11-27 05:00", "2026-11-27 06:00"),
        tasks=(TaskResult(UUID(int=1), "placed", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_BLOCK_IN_PAST"):
        check(output, inp)


def test_overflow_chunks_must_start_at_or_after_the_deadline() -> None:
    builder = InputBuilder(now=at("2026-11-27 05:00"))
    builder.task(id=UUID(int=1), remaining_min=60, deadline=at("2026-11-27 14:00"))
    inp = builder.build()
    output = _output(
        _block("2026-11-27 13:30", "2026-11-27 14:30", meta={"overflow": True}),
        tasks=(TaskResult(UUID(int=1), "partial", 60, 0),),
    )

    with pytest.raises(EngineInvariantError, match="INV_OVERFLOW_BEFORE_DEADLINE"):
        check(output, inp)
