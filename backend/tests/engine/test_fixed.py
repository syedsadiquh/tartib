from __future__ import annotations

from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at

from scheduler.engine.fixed import place_fixed, place_frozen, place_meetings, place_pinned
from scheduler.engine.occupancy import Occupied
from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State
from scheduler.engine.types import Interval


def test_place_fixed_flags_conflicts_with_preplaced_higher_rank() -> None:
    inp = (
        InputBuilder()
        .now(at("2026-11-27 05:00"))
        .pinned(at("2026-11-27 13:00"), at("2026-11-27 13:30"), title="Focus")
        .build()
    )
    state = State(inp)
    prayer_id = UUID(int=90)
    state.occupancy.add(
        Occupied(
            interval=Interval(at("2026-11-27 13:00"), at("2026-11-27 13:30")),
            buffer_after_min=0,
            kind="prayer",
            rank_key="prayers",
            ref=("prayer", prayer_id),
            title="Dhuhr",
        )
    )

    place_fixed(state, inp.fixed, "pinned", RuleCode.PINNED_CONFLICT)

    assert len(state.flags) == 1
    assert state.flags[0].code == RuleCode.PINNED_CONFLICT
    assert state.flags[0].blocked_by == (prayer_id,)
    assert state.flags[0].detail == "Focus overlaps Dhuhr"


def test_pinned_overlap_with_meeting_is_not_a_conflict() -> None:
    inp = (
        InputBuilder()
        .now(at("2026-11-27 05:00"))
        .meeting(
            at("2026-11-27 13:00"),
            at("2026-11-27 14:00"),
            summary="Class",
            id="event-1",
        )
        .pinned(at("2026-11-27 13:00"), at("2026-11-27 13:30"), title="Worked")
        .build()
    )
    state = State(inp)

    place_meetings(state)
    place_pinned(state)

    assert state.flags == []
    assert (
        len(state.occupancy.overlapping(Interval(at("2026-11-27 13:00"), at("2026-11-27 13:30"))))
        == 2
    )


def test_pinned_block_is_logged_once_per_run() -> None:
    inp = (
        InputBuilder()
        .now(at("2026-11-27 05:00"))
        .pinned(at("2026-11-27 13:00"), at("2026-11-27 13:30"), title="Focus")
        .build()
    )
    state = State(inp)

    place_pinned(state)
    place_pinned(state)

    assert [entry.rule for entry in state.log] == [RuleCode.PINNED_LEFT_ALONE]


def test_frozen_task_block_is_occupied_with_its_effort_buffer() -> None:
    inp = (
        InputBuilder()
        .now(at("2026-11-27 13:00"))
        .frozen(
            at("2026-11-27 12:00"),
            at("2026-11-27 13:00"),
            block_kind="task_chunk",
            effort_key="high",
            title="Running task",
        )
        .build()
    )
    state = State(inp)

    place_frozen(state)

    occupied = state.occupancy.overlapping(
        Interval(at("2026-11-27 12:00"), at("2026-11-27 13:00"))
    )[0]
    assert occupied.rank_key == "frozen"
    assert occupied.kind == "frozen"
    assert occupied.buffer_after_min == inp.settings.buffers_by_effort["high"]
    assert state.flags == []
    assert state.log == []


def test_meeting_ids_map_to_stable_occupancy_uuids() -> None:
    first = (
        InputBuilder()
        .now(at("2026-11-27 05:00"))
        .meeting(at("2026-11-27 13:00"), at("2026-11-27 14:00"), id="external-1")
        .build()
    )
    second = (
        InputBuilder()
        .now(at("2026-11-27 05:00"))
        .meeting(at("2026-11-27 13:00"), at("2026-11-27 14:00"), id="external-1")
        .build()
    )
    first_state = State(first)
    second_state = State(second)

    place_meetings(first_state)
    place_meetings(second_state)

    first_ref = first_state.occupancy.overlapping(
        Interval(at("2026-11-27 13:00"), at("2026-11-27 14:00"))
    )[0].ref
    second_ref = second_state.occupancy.overlapping(
        Interval(at("2026-11-27 13:00"), at("2026-11-27 14:00"))
    )[0].ref
    assert first_ref == second_ref
    assert first_ref[0] == "meeting"
    assert first_ref[1].version == 5
