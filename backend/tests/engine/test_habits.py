from __future__ import annotations

from datetime import date, time
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine.fixed import place_frozen, place_meetings, place_pinned
from scheduler.engine.habits import _best_start, place_habits
from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State
from scheduler.engine.timeutil import IntervalSet
from scheduler.engine.types import Interval, OccurrenceIn


def _habit(builder: InputBuilder, **overrides: object) -> UUID:
    values: dict[str, object] = {
        "name": "Quran",
        "weekdays": frozenset({5}),
        "ideal_min": 60,
        "min_min": 30,
        "not_before": time(12),
        "not_after": time(16),
        "ideal_time": time(13),
        "active_from": date(2026, 11, 27),
    }
    values.update(overrides)
    builder.habit(**values)
    return UUID(int=1)


def _builder(now: str = "2026-11-27 05:00", *, days: int = 1) -> InputBuilder:
    return InputBuilder(now=at(now), engine_settings=settings(planning_window_days=days))


def _run(builder: InputBuilder) -> State:
    state = State(builder.build())
    place_frozen(state)
    place_meetings(state)
    place_pinned(state)
    place_habits(state)
    return state


def test_habit_is_placed_at_ideal_time_in_its_window() -> None:
    builder = _builder()
    habit_id = _habit(builder)

    state = _run(builder)

    block = state.planned_blocks[0]
    assert (block.start, block.end, block.rule) == (
        at("2026-11-27 13:00"),
        at("2026-11-27 14:00"),
        RuleCode.HABIT_PLACED,
    )
    assert block.ref_id == habit_id
    assert state.habit_results[0].planned_min == 60


def test_ideal_slot_taken_by_meeting_moves_to_nearest_free_slot() -> None:
    builder = _builder()
    _habit(builder)
    builder.meeting(at("2026-11-27 12:30"), at("2026-11-27 13:30"))

    state = _run(builder)

    assert state.planned_blocks[0].start == at("2026-11-27 13:30")
    assert state.planned_blocks[0].rule == RuleCode.HABIT_MOVED
    assert state.log[-1].rule == RuleCode.HABIT_MOVED


def test_literal_pressure_compresses_to_longest_available_grid_length() -> None:
    builder = _builder()
    _habit(
        builder,
        ideal_min=90,
        min_min=30,
        ideal_time=time(12, 30),
        not_after=time(14),
    )
    builder.meeting(at("2026-11-27 12:00"), at("2026-11-27 12:30"))
    builder.meeting(at("2026-11-27 13:30"), at("2026-11-27 14:00"))

    state = _run(builder)

    block = state.planned_blocks[0]
    assert block.start == at("2026-11-27 12:30")
    assert block.end == at("2026-11-27 13:30")
    assert block.rule == RuleCode.HABIT_FIT_COMPRESSED
    assert block.meta["compressed_min"] == 30
    assert state.habit_results[0].compressed_min == 30


def test_hard_habit_that_cannot_fit_is_flagged_without_compression() -> None:
    builder = _builder()
    habit_id = _habit(builder, ideal_min=60, min_min=60, compressible=False)
    builder.meeting(at("2026-11-27 12:00"), at("2026-11-27 15:30"))

    state = _run(builder)

    assert state.planned_blocks == []
    assert [(flag.code, flag.subject_id) for flag in state.flags] == [
        (RuleCode.HABIT_NO_ROOM, habit_id)
    ]
    assert state.habit_results[0].planned_min is None


def test_completed_skipped_and_missed_occurrences_are_not_placed() -> None:
    builder = _builder()
    habit_id = _habit(
        builder,
        occurrences={
            date(2026, 11, 27): OccurrenceIn(
                date=date(2026, 11, 27), state="skipped", occurrence_id=UUID(int=77)
            )
        },
    )

    state = _run(builder)

    assert state.planned_blocks == []
    assert state.flags == []
    assert all(result.habit_id != habit_id for result in state.habit_results)


def test_habit_occurs_only_on_selected_weekdays_after_active_from() -> None:
    builder = _builder(days=3)
    habit_id = _habit(
        builder,
        weekdays=frozenset({5, 6, 7}),
        active_from=date(2026, 11, 29),
    )

    state = _run(builder)

    assert len(state.planned_blocks) == 1
    assert state.planned_blocks[0].ref_id == habit_id
    assert state.planned_blocks[0].occurrence_date == date(2026, 11, 29)


def test_window_that_has_passed_today_is_not_placed_today() -> None:
    builder = _builder("2026-11-27 13:00")
    _habit(builder, not_before=time(8), not_after=time(12), ideal_time=time(9))

    state = _run(builder)

    assert state.planned_blocks == []
    assert state.habit_results == []


def test_pinned_occurrence_is_not_duplicated() -> None:
    builder = _builder()
    occurrence_id = UUID(int=77)
    _habit(
        builder,
        occurrences={
            date(2026, 11, 27): OccurrenceIn(
                date=date(2026, 11, 27), state="scheduled", occurrence_id=occurrence_id
            )
        },
    )
    builder.pinned(
        at("2026-11-27 13:00"),
        at("2026-11-27 14:00"),
        ref_type="habit",
        ref_id=occurrence_id,
        block_kind="habit",
    )

    state = _run(builder)

    assert state.planned_blocks == []
    assert state.habit_results == []


def test_habit_durations_are_rounded_up_to_the_configured_grid() -> None:
    builder = _builder()
    _habit(builder, ideal_min=61, min_min=31, compressible=True)

    state = _run(builder)

    assert (state.planned_blocks[0].end - state.planned_blocks[0].start).total_seconds() == 65 * 60


def test_ended_habit_has_no_occurrences() -> None:
    builder = _builder()
    _habit(builder, state="ended")

    state = _run(builder)

    assert state.planned_blocks == []
    assert state.habit_results == []


def test_overnight_window_is_flagged_as_empty_pending_decision() -> None:
    builder = _builder()
    habit_id = _habit(builder, not_before=time(20), not_after=time(6), ideal_time=time(21))

    state = _run(builder)

    assert state.planned_blocks == []
    assert [(flag.code, flag.subject_id) for flag in state.flags] == [
        (RuleCode.HABIT_NO_ROOM, habit_id)
    ]


def test_best_start_skips_a_long_enough_off_grid_interval_with_no_grid_fit() -> None:
    free = IntervalSet([Interval(at("2026-11-27 12:02"), at("2026-11-27 13:02"))])

    assert _best_start(free, 60, at("2026-11-27 12:30"), 5) is None
