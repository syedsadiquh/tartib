from __future__ import annotations

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from scheduler.engine.timeutil import (
    IntervalSet,
    ceil_to_grid,
    daterange,
    floor_to_grid,
    local_date,
    local_dt,
)
from scheduler.engine.types import Interval

IST = ZoneInfo("Asia/Kolkata")


def _at(hour: int, minute: int, *, day: int = 27, second: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, second, tzinfo=IST)


def test_interval_uses_half_open_boundaries_and_returns_intersection() -> None:
    left = Interval(_at(13, 0), _at(14, 0))
    overlap = Interval(_at(13, 30), _at(14, 30))
    touching = Interval(_at(14, 0), _at(15, 0))

    assert left.minutes() == 60
    assert left.overlaps(overlap)
    assert not left.overlaps(touching)
    assert left.contains(Interval(_at(13, 15), _at(13, 45)))
    assert not left.contains(overlap)
    assert left.intersect(overlap) == Interval(_at(13, 30), _at(14, 0))
    assert left.intersect(touching) is None


def test_interval_minutes_measure_elapsed_time_across_offsets() -> None:
    start = datetime(2026, 11, 27, 13, 0, tzinfo=IST)
    end = datetime(2026, 11, 27, 8, 0, tzinfo=UTC)

    assert Interval(start, end).minutes() == 30


def test_interval_set_add_merges_overlap_adjacency_and_sorts() -> None:
    intervals = IntervalSet(
        [
            Interval(_at(15, 0), _at(16, 0)),
            Interval(_at(13, 0), _at(14, 0)),
            Interval(_at(14, 0), _at(15, 30)),
            Interval(_at(12, 0), _at(12, 0)),
        ]
    )

    assert list(intervals.iter()) == [Interval(_at(13, 0), _at(16, 0))]
    assert intervals.total_minutes() == 180


def test_interval_set_subtract_splits_and_removes_edges() -> None:
    intervals = IntervalSet([Interval(_at(13, 0), _at(17, 0))])
    intervals.subtract(Interval(_at(14, 0), _at(15, 0)))
    assert list(intervals.iter()) == [
        Interval(_at(13, 0), _at(14, 0)),
        Interval(_at(15, 0), _at(17, 0)),
    ]

    intervals.subtract(Interval(_at(13, 0), _at(13, 30)))
    intervals.subtract(Interval(_at(16, 0), _at(18, 0)))
    assert list(intervals.iter()) == [
        Interval(_at(13, 30), _at(14, 0)),
        Interval(_at(15, 0), _at(16, 0)),
    ]


def test_interval_set_subtract_handles_disjoint_empty_and_full_removal() -> None:
    intervals = IntervalSet([Interval(_at(13, 0), _at(14, 0))])
    intervals.subtract(Interval(_at(15, 0), _at(16, 0)))
    intervals.subtract(Interval(_at(13, 30), _at(13, 30)))
    assert list(intervals.iter()) == [Interval(_at(13, 0), _at(14, 0))]

    intervals.subtract(Interval(_at(12, 0), _at(15, 0)))
    assert list(intervals.iter()) == []
    assert intervals.total_minutes() == 0


def test_interval_set_subtract_set_and_intersect() -> None:
    intervals = IntervalSet([Interval(_at(13, 0), _at(15, 0)), Interval(_at(16, 0), _at(18, 0))])
    intervals.subtract_set(IntervalSet([Interval(_at(14, 0), _at(17, 0))]))
    assert list(intervals.iter()) == [
        Interval(_at(13, 0), _at(14, 0)),
        Interval(_at(17, 0), _at(18, 0)),
    ]

    intersection = intervals.intersect(Interval(_at(13, 30), _at(17, 30)))
    assert list(intersection.iter()) == [
        Interval(_at(13, 30), _at(14, 0)),
        Interval(_at(17, 0), _at(17, 30)),
    ]


def test_grid_rounding_uses_local_wall_clock_minutes() -> None:
    value = _at(13, 12)
    assert ceil_to_grid(value, 5, IST) == _at(13, 15)
    assert floor_to_grid(value, 5, IST) == _at(13, 10)
    assert ceil_to_grid(_at(13, 15, second=1), 5, IST) == _at(13, 20)
    assert ceil_to_grid(_at(13, 15), 5, IST) == _at(13, 15)


def test_grid_rounding_rolls_up_to_next_local_midnight() -> None:
    assert ceil_to_grid(_at(23, 59), 5, IST) == datetime(2026, 11, 28, 0, 0, tzinfo=IST)
    assert floor_to_grid(_at(23, 59), 5, IST) == _at(23, 55)


def test_grid_rounding_skips_nonexistent_daylight_saving_times() -> None:
    london = ZoneInfo("Europe/London")
    before_gap = datetime(2026, 3, 29, 0, 58, tzinfo=london)

    assert ceil_to_grid(before_gap, 60, london) == datetime(2026, 3, 29, 2, 0, tzinfo=london)


def test_grid_rounding_handles_skipped_local_midnight() -> None:
    sao_paulo = ZoneInfo("America/Sao_Paulo")
    after_gap = datetime(2018, 11, 4, 1, 30, tzinfo=sao_paulo)

    assert floor_to_grid(after_gap, 120, sao_paulo) == datetime(2018, 11, 3, 0, 0, tzinfo=sao_paulo)
    assert ceil_to_grid(after_gap, 24 * 60 + 1, sao_paulo) == datetime(
        2018, 11, 5, 0, 0, tzinfo=sao_paulo
    )


@pytest.mark.parametrize("granularity", [0, -5])
def test_grid_rounding_rejects_non_positive_granularity(granularity: int) -> None:
    with pytest.raises(ValueError, match="granularity_min must be positive"):
        ceil_to_grid(_at(13, 0), granularity, IST)


def test_grid_rounding_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="value must be timezone-aware"):
        floor_to_grid(datetime(2026, 11, 27, 13, 0), 5, IST)


def test_local_date_converts_timezone_before_taking_date() -> None:
    value = datetime(2026, 11, 27, 18, 40, tzinfo=UTC)
    assert local_date(value, IST) == date(2026, 11, 28)


def test_local_date_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="value must be timezone-aware"):
        local_date(datetime(2026, 11, 27, 13, 0), IST)


def test_local_dt_combines_wall_clock_values_with_timezone() -> None:
    assert local_dt(date(2026, 11, 27), time(13, 0), IST) == _at(13, 0)


def test_daterange_is_inclusive_and_empty_for_reversed_bounds() -> None:
    assert list(daterange(date(2026, 11, 27), date(2026, 11, 29))) == [
        date(2026, 11, 27),
        date(2026, 11, 28),
        date(2026, 11, 29),
    ]
    assert list(daterange(date(2026, 11, 29), date(2026, 11, 27))) == []
