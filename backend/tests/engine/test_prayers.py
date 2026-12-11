from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine.fixed import place_frozen, place_meetings, place_pinned
from scheduler.engine.occupancy import Occupied
from scheduler.engine.prayers import _transition_gap_ok, place_prayers
from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State
from scheduler.engine.types import Interval


def _dhuhr(builder: InputBuilder, **overrides: object) -> UUID:
    values: dict[str, object] = {
        "name": "dhuhr",
        "anchor": at("2026-11-27 13:00"),
        "window_start": at("2026-11-27 13:00"),
        "window_end": at("2026-11-27 14:00"),
    }
    values.update(overrides)
    builder.prayer(**values)
    return UUID(int=1)


def _isha(builder: InputBuilder, **overrides: object) -> None:
    values: dict[str, object] = {
        "name": "isha",
        "anchor": at("2026-11-27 19:45"),
        "window_start": at("2026-11-27 19:35"),
        "window_end": at("2026-11-27 20:30"),
    }
    values.update(overrides)
    builder.prayer(**values)


def _run(builder: InputBuilder) -> State:
    state = State(builder.build())
    place_frozen(state)
    place_meetings(state)
    place_pinned(state)
    place_prayers(state)
    return state


def test_prayer_with_no_meeting_is_placed_at_preferred_time() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    prayer_id = _dhuhr(builder)

    state = _run(builder)

    block = state.planned_blocks[0]
    assert (block.start, block.end, block.rule) == (
        at("2026-11-27 13:00"),
        at("2026-11-27 13:30"),
        RuleCode.PRAYER_PLACED,
    )
    assert state.prayer_results[0].instance_id == prayer_id
    assert state.prayer_results[0].state == "normal"


def test_a1_shifts_dhuhr_after_meeting_and_transition_gap() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    _dhuhr(builder)
    builder.meeting(at("2026-11-27 13:00"), at("2026-11-27 13:15"), summary="Class")

    state = _run(builder)

    block = state.planned_blocks[0]
    assert block.start == at("2026-11-27 13:20")
    assert block.end == at("2026-11-27 13:50")
    assert block.rule == RuleCode.PRAYER_SHIFTED
    assert state.prayer_results[0].state == "shifted"


def test_candidate_inside_after_meeting_gap_is_rejected() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    prayer_id = _dhuhr(builder)
    builder.meeting(at("2026-11-27 13:05"), at("2026-11-27 13:10"))

    state = _run(builder)

    block = next(block for block in state.planned_blocks if block.ref_id == prayer_id)
    assert block.start == at("2026-11-27 13:15")


def test_candidate_inside_before_meeting_gap_is_rejected() -> None:
    config = settings()
    prayer_rules = dict(config.prayer_rules)
    prayer_rules["dhuhr"] = replace(prayer_rules["dhuhr"], edge_min=0)
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=replace(config, prayer_rules=prayer_rules),
    )
    prayer_id = _dhuhr(builder)
    builder.meeting(at("2026-11-27 12:59"), at("2026-11-27 13:05"))
    builder.meeting(at("2026-11-27 13:45"), at("2026-11-27 13:50"))
    _isha(builder)

    state = _run(builder)

    assert (
        next(block for block in state.planned_blocks if block.ref_id == prayer_id).block_kind
        == "qada"
    )


def test_transition_gap_before_meeting_rejects_edge_candidate() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    _dhuhr(builder, anchor=at("2026-11-27 13:10"))
    builder.meeting(at("2026-11-27 13:05"), at("2026-11-27 13:15"))
    builder.meeting(at("2026-11-27 13:45"), at("2026-11-27 13:50"))
    _isha(builder)

    state = _run(builder)

    assert (
        next(block for block in state.planned_blocks if block.ref_id == UUID(int=1)).block_kind
        == "qada"
    )


def test_too_narrow_protected_core_defers_prayer_to_qada() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    prayer_id = _dhuhr(
        builder,
        window_start=at("2026-11-27 13:00"),
        window_end=at("2026-11-27 13:20"),
    )
    builder.meeting(at("2026-11-27 13:00"), at("2026-11-27 13:05"))
    _isha(builder)

    state = _run(builder)

    assert (
        next(block for block in state.planned_blocks if block.ref_id == prayer_id).block_kind
        == "qada"
    )


def test_qada_without_room_before_midnight_is_flagged() -> None:
    builder = InputBuilder(
        now=at("2026-11-27 23:35"),
        engine_settings=settings(qada_cap_per_day=1),
    )
    builder.meeting(at("2026-11-27 23:30"), at("2026-11-27 23:40"))
    prayer_id = _dhuhr(
        builder,
        state="qada",
        anchor=at("2026-11-27 13:00"),
        window_start=at("2026-11-27 13:00"),
        window_end=at("2026-11-27 14:00"),
    )

    state = _run(builder)

    assert state.planned_blocks == []
    assert [(flag.code, flag.subject_id) for flag in state.flags] == [
        (RuleCode.PRAYER_QADA_NO_ROOM, prayer_id)
    ]


def test_non_meeting_occupancy_does_not_apply_transition_gap() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    state = State(builder.build())
    state.occupancy.add(
        Occupied(
            interval=Interval(at("2026-11-27 13:00"), at("2026-11-27 13:30")),
            buffer_after_min=0,
            kind="pinned",
            rank_key="pinned",
            ref=("task", UUID(int=90)),
            title="Focus",
        )
    )

    assert _transition_gap_ok(state, Interval(at("2026-11-27 13:30"), at("2026-11-27 14:00")))


def test_qada_uses_an_existing_pinned_isha_end() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    qada_id = _dhuhr(
        builder,
        state="qada",
        anchor=at("2026-11-27 13:00"),
        window_start=at("2026-11-27 13:00"),
        window_end=at("2026-11-27 14:00"),
    )
    isha_id = UUID(int=90)
    _isha(builder, instance_id=isha_id)
    builder.pinned(
        at("2026-11-27 20:00"),
        at("2026-11-27 20:45"),
        ref_type="prayer",
        ref_id=isha_id,
        block_kind="prayer",
        title="Isha",
    )

    state = _run(builder)

    qada = next(block for block in state.planned_blocks if block.ref_id == qada_id)
    assert qada.start == at("2026-11-27 20:45")


def test_blocked_prayer_becomes_qada_after_isha_and_stacks() -> None:
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=settings(qada_gap_min=10),
    )
    first_id = _dhuhr(builder)
    second_id = UUID(int=20)
    builder.prayer(
        instance_id=second_id,
        name="asr",
        anchor=at("2026-11-27 15:35"),
        window_start=at("2026-11-27 15:00"),
        window_end=at("2026-11-27 16:30"),
    )
    _isha(builder)
    builder.meeting(at("2026-11-27 13:00"), at("2026-11-27 14:00"), summary="Busy Dhuhr")
    builder.meeting(at("2026-11-27 15:00"), at("2026-11-27 16:30"), summary="Busy Asr")

    state = _run(builder)

    qadas = [block for block in state.planned_blocks if block.block_kind == "qada"]
    assert [block.ref_id for block in qadas] == [first_id, second_id]
    assert [block.start for block in qadas] == [at("2026-11-27 20:40"), at("2026-11-27 21:20")]
    assert [block.meta["qada_index"] for block in qadas] == [1, 2]
    assert [block.rule for block in qadas] == [RuleCode.PRAYER_QADA, RuleCode.PRAYER_QADA_STACKED]


def test_drift_is_flagged_and_marks_placed_block() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    prayer_id = _dhuhr(builder, drift_flag=True, drift_min=12)

    state = _run(builder)

    assert state.planned_blocks[0].meta == {"drift": True}
    assert [(flag.code, flag.subject_id) for flag in state.flags] == [
        (RuleCode.PRAYER_DRIFT, prayer_id)
    ]


def test_friday_jummah_is_processed_without_a_dhuhr_input() -> None:
    builder = InputBuilder().now(at("2026-11-27 05:00"))
    builder.prayer(
        name="jummah",
        anchor=at("2026-11-27 12:45"),
        window_start=at("2026-11-27 12:30"),
        window_end=at("2026-11-27 14:00"),
    )

    state = _run(builder)

    assert len(state.planned_blocks) == 1
    assert state.planned_blocks[0].title == "Jummah"
    assert state.planned_blocks[0].end - state.planned_blocks[0].start == timedelta(minutes=60)


def test_prayed_passed_and_fixed_prayers_are_not_duplicated() -> None:
    builder = InputBuilder().now(at("2026-11-27 13:00"))
    prayed_id = UUID(int=1)
    builder.prayer(
        instance_id=prayed_id,
        name="dhuhr",
        anchor=at("2026-11-27 13:00"),
        window_start=at("2026-11-27 13:00"),
        window_end=at("2026-11-27 14:00"),
        state="prayed",
    )
    builder.prayer(
        instance_id=UUID(int=3),
        name="fajr",
        anchor=at("2026-11-27 05:15"),
        window_start=at("2026-11-27 05:00"),
        window_end=at("2026-11-27 06:00"),
    )
    builder.prayer(
        instance_id=UUID(int=4),
        name="asr",
        anchor=at("2026-11-27 15:35"),
        window_start=at("2026-11-27 15:00"),
        window_end=at("2026-11-27 16:30"),
    )
    builder.pinned(
        at("2026-11-27 15:30"),
        at("2026-11-27 16:00"),
        ref_type="prayer",
        ref_id=UUID(int=4),
        block_kind="prayer",
    )

    state = _run(builder)

    assert state.planned_blocks == []
    assert state.prayer_results == []


def test_pending_qada_at_night_is_scheduled_from_now() -> None:
    builder = InputBuilder(
        now=at("2026-11-27 22:00"),
        engine_settings=settings(qada_cap_per_day=1),
    )
    prayer_id = _dhuhr(
        builder,
        state="qada",
        window_start=at("2026-11-27 13:00"),
        window_end=at("2026-11-27 14:00"),
    )
    _isha(builder)
    builder.meeting(at("2026-11-27 22:00"), at("2026-11-27 22:10"))

    state = _run(builder)

    assert state.planned_blocks[0].ref_id == prayer_id
    assert state.planned_blocks[0].start == at("2026-11-27 22:10")
    assert state.flags == []


def test_qada_cap_flags_extra_prayer() -> None:
    builder = InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=settings(qada_cap_per_day=0),
    )
    prayer_id = _dhuhr(builder)
    _isha(builder)
    builder.meeting(at("2026-11-27 13:00"), at("2026-11-27 14:00"))

    state = _run(builder)

    assert [block for block in state.planned_blocks if block.block_kind == "qada"] == []
    assert [(flag.code, flag.subject_id) for flag in state.flags] == [
        (RuleCode.PRAYER_QADA_CAP, prayer_id)
    ]
