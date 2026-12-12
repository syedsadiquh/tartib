from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from scheduler.engine.occupancy import Occupancy, Occupied
from scheduler.engine.types import Interval

IST = ZoneInfo("Asia/Kolkata")


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 27, hour, minute, tzinfo=IST)


def _at_offset(minutes: int) -> datetime:
    return _at(13, 0) + timedelta(minutes=minutes)


def _occupied(start: int, end: int, *, buffer: int = 0, index: int = 1) -> Occupied:
    return Occupied(
        interval=Interval(_at_offset(start), _at_offset(end)),
        buffer_after_min=buffer,
        kind="task_chunk",
        rank_key="tasks",
        ref=("task", UUID(int=index)),
        title=f"task-{index}",
    )


def test_occupied_rejects_negative_buffer() -> None:
    with pytest.raises(ValueError, match="buffer_after_min must be zero or positive"):
        _occupied(0, 10, buffer=-1)


def test_occupancy_blocks_actual_interval_plus_buffer_and_merges() -> None:
    occupancy = Occupancy()
    first = _occupied(0, 30, buffer=15, index=1)
    second = _occupied(40, 60, buffer=5, index=2)
    occupancy.add(second)
    occupancy.add(first)

    assert list(occupancy.blocked().iter()) == [Interval(_at(13, 0), _at(14, 5))]
    assert occupancy.overlapping(Interval(_at(13, 35), _at(13, 45))) == [second]
    assert occupancy.overlapping(Interval(_at(13, 30), _at(13, 40))) == []


def test_occupancy_next_start_is_strictly_after_and_uses_chronological_order() -> None:
    occupancy = Occupancy()
    first = _occupied(0, 10, index=1)
    second = _occupied(20, 30, index=2)
    occupancy.add(second)
    occupancy.add(first)

    assert occupancy.next_start_after(_at(13, 0)) == _at(13, 20)
    assert occupancy.next_start_after(_at(13, 20)) is None
    assert occupancy.next_start_after(_at(12, 0)) == _at(13, 0)


def test_occupancy_next_start_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="value must be timezone-aware"):
        Occupancy().next_start_after(datetime(2026, 11, 27, 13, 0))


def test_occupancy_remove_matches_reference_and_interval_only() -> None:
    occupancy = Occupancy()
    first = _occupied(0, 10, index=1)
    second = _occupied(20, 30, index=2)
    occupancy.add(first)
    occupancy.add(second)

    occupancy.remove(first.ref, second.interval)
    assert occupancy.overlapping(Interval(_at(13, 0), _at(13, 10))) == [first]
    occupancy.remove(first.ref, first.interval)
    assert occupancy.overlapping(Interval(_at(13, 0), _at(13, 10))) == []


def test_blocked_union_follows_the_next_add_and_remove() -> None:
    """The union is memoised, so both mutations must drop it."""
    occupancy = Occupancy()
    first = _occupied(0, 10, index=1)
    occupancy.add(first)
    assert list(occupancy.blocked().iter()) == [Interval(_at(13, 0), _at(13, 10))]

    second = _occupied(20, 30, index=2)
    occupancy.add(second)
    assert list(occupancy.blocked().iter()) == [
        Interval(_at(13, 0), _at(13, 10)),
        Interval(_at(13, 20), _at(13, 30)),
    ]

    occupancy.remove(second.ref, second.interval)
    assert list(occupancy.blocked().iter()) == [Interval(_at(13, 0), _at(13, 10))]


def test_blocked_hands_out_a_copy_the_caller_may_cut() -> None:
    occupancy = Occupancy()
    occupancy.add(_occupied(0, 30, index=1))

    cut = occupancy.blocked().subtract(Interval(_at(13, 10), _at(13, 20)))

    assert list(cut.iter()) == [
        Interval(_at(13, 0), _at(13, 10)),
        Interval(_at(13, 20), _at(13, 30)),
    ]
    assert list(occupancy.blocked().iter()) == [Interval(_at(13, 0), _at(13, 30))]
