"""Pure time and interval helpers used by the scheduling engine."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, time, timedelta, tzinfo

from scheduler.engine.types import Interval, utc


def _instant(value: datetime) -> datetime:
    return utc(value)


def _require_aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def _local_candidate(day: date, minute: int, tz: tzinfo, fold: int) -> datetime | None:
    candidate = datetime.combine(
        day,
        time(hour=minute // 60, minute=minute % 60, fold=fold),  # noqa: E501  # noqa: magic: minutes per hour
        tzinfo=tz,
    )
    round_trip = candidate.astimezone(UTC).astimezone(tz)
    if round_trip.replace(tzinfo=None) != candidate.replace(tzinfo=None):
        return None
    return candidate


class IntervalSet:
    """A mutable, chronological union of non-empty, merged intervals."""

    def __init__(self, intervals: Iterable[Interval] = ()) -> None:
        self._intervals = self._merge(interval for interval in intervals)

    @staticmethod
    def _merge(intervals: Iterable[Interval]) -> list[Interval]:
        ordered = sorted(
            (
                (start, end, interval)
                for interval in intervals
                if (start := _instant(interval.start)) < (end := _instant(interval.end))
            ),
            key=lambda item: (item[0], item[1]),
        )
        merged: list[Interval] = []
        merged_ends: list[datetime] = []
        for start, end, current in ordered:
            if not merged or start > merged_ends[-1]:
                merged.append(current)
                merged_ends.append(end)
                continue
            if end > merged_ends[-1]:
                previous = merged[-1]
                merged[-1] = Interval(previous.start, current.end)
                merged_ends[-1] = end
        return merged

    def copy(self) -> IntervalSet:
        """Return an equal set whose own mutations leave this one untouched."""
        clone = IntervalSet()
        clone._intervals = list(self._intervals)
        return clone

    def add(self, interval: Interval) -> IntervalSet:
        """Add an interval, merging overlaps and adjacency, and return this set."""
        self._intervals = self._merge((*self._intervals, interval))
        return self

    def subtract(self, interval: Interval) -> IntervalSet:
        """Remove ``interval`` from each member and return this set."""
        cut_start = _instant(interval.start)
        cut_end = _instant(interval.end)
        if cut_start == cut_end:
            return self

        remaining: list[Interval] = []
        for current in self._intervals:
            current_start = _instant(current.start)
            current_end = _instant(current.end)
            if cut_start >= current_end or cut_end <= current_start:
                remaining.append(current)
                continue

            if current_start < cut_start:
                left_end = interval.start.astimezone(current.end.tzinfo)
                remaining.append(Interval(current.start, left_end))
            if cut_end < current_end:
                right_start = interval.end.astimezone(current.start.tzinfo)
                remaining.append(Interval(right_start, current.end))

        self._intervals = remaining
        return self

    def subtract_set(self, intervals: IntervalSet) -> IntervalSet:
        """Remove every interval in ``intervals`` and return this set."""
        for interval in intervals.iter():
            self.subtract(interval)
        return self

    def intersect(self, interval: Interval) -> IntervalSet:
        """Return a new set containing the intersections with ``interval``."""
        return IntervalSet(
            intersection
            for current in self._intervals
            if (intersection := current.intersect(interval)) is not None
        )

    def iter(self) -> Iterator[Interval]:
        """Iterate in chronological order without exposing the backing list."""
        return iter(tuple(self._intervals))

    def total_minutes(self) -> int:
        return sum(interval.minutes() for interval in self._intervals)


def _local_grid(value: datetime, granularity_min: int, tz: tzinfo, *, ceil: bool) -> datetime:
    if granularity_min <= 0:
        raise ValueError("granularity_min must be positive")
    _require_aware(value, "value")

    local = value.astimezone(tz)
    minute = local.hour * 60 + local.minute
    if ceil and (local.second != 0 or local.microsecond != 0):
        minute += 1

    if ceil:
        minute = ((minute + granularity_min - 1) // granularity_min) * granularity_min
    else:
        minute = (minute // granularity_min) * granularity_min

    step = granularity_min if ceil else -granularity_min
    while 0 <= minute < 24 * 60:
        candidate = _local_candidate(local.date(), minute, tz, local.fold)
        if candidate is not None:
            return candidate
        minute += step

    if ceil:
        return datetime.combine(local.date() + timedelta(days=1), time.min, tzinfo=tz)
    previous_day = local.date() - timedelta(days=1)
    return datetime.combine(previous_day, time.min, tzinfo=tz)


def ceil_to_grid(value: datetime, granularity_min: int, tz: tzinfo) -> datetime:
    """Round up to a local wall-clock grid boundary, resetting at local midnight."""
    return _local_grid(value, granularity_min, tz, ceil=True)


def floor_to_grid(value: datetime, granularity_min: int, tz: tzinfo) -> datetime:
    """Round down to a local wall-clock grid boundary, resetting at local midnight."""
    return _local_grid(value, granularity_min, tz, ceil=False)


def local_dt(day: date, clock: time, tz: tzinfo) -> datetime:
    """Construct the supplied wall-clock date and time in ``tz``."""
    return datetime.combine(day, clock.replace(tzinfo=None), tzinfo=tz)


def local_date(value: datetime, tz: tzinfo) -> date:
    """Return the calendar date after converting an aware datetime to ``tz``."""
    _require_aware(value, "value")
    return value.astimezone(tz).date()


def daterange(start: date, end: date) -> Iterator[date]:
    """Yield calendar dates from ``start`` through ``end``, inclusive."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)
