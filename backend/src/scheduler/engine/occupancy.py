"""Mutable placement occupancy and its blocking intervals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from scheduler.engine.timeutil import IntervalSet
from scheduler.engine.types import Interval


def _instant(value: datetime) -> datetime:
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class Occupied:
    interval: Interval
    buffer_after_min: int
    kind: str
    rank_key: str
    ref: tuple[str, UUID]
    title: str
    placement_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.buffer_after_min < 0:
            raise ValueError("buffer_after_min must be zero or positive")


class Occupancy:
    """Keep source blocks ordered and expose their actual and blocked spans."""

    def __init__(self) -> None:
        self._items: list[Occupied] = []
        self._blocked: IntervalSet | None = None

    @property
    def items(self) -> tuple[Occupied, ...]:
        """Return an immutable snapshot of source occupancy in deterministic order."""
        return tuple(self._items)

    def add(self, occupied: Occupied) -> None:
        self._items.append(occupied)
        self._items.sort(
            key=lambda item: (
                _instant(item.interval.start),
                _instant(item.interval.end),
                item.kind,
                item.rank_key,
                item.ref,
            )
        )
        self._blocked = None

    def remove(self, ref: tuple[str, UUID], interval: Interval) -> None:
        """Remove the first exact source match; a missing match leaves occupancy intact."""
        start = _instant(interval.start)
        end = _instant(interval.end)
        for index, item in enumerate(self._items):
            if (
                item.ref == ref
                and _instant(item.interval.start) == start
                and _instant(item.interval.end) == end
            ):
                del self._items[index]
                self._blocked = None
                return

    def blocked(self) -> IntervalSet:
        """Return the merged union of each block and its configured trailing buffer.

        Memoised until the next add/remove: the task search asks for the same
        occupancy once per candidate day, and rebuilding the set each time was
        most of the 60-task benchmark (NFR-7). The caller receives a copy it may
        cut, so a subtraction never corrupts the cached union.
        """
        if self._blocked is None:
            self._blocked = IntervalSet(
                Interval(
                    item.interval.start,
                    (
                        item.interval.end.astimezone(UTC) + timedelta(minutes=item.buffer_after_min)
                    ).astimezone(item.interval.end.tzinfo),
                )
                for item in self._items
            )
        return self._blocked.copy()

    def overlapping(self, interval: Interval) -> list[Occupied]:
        """Return source blocks whose actual spans overlap ``interval``."""
        return [item for item in self._items if item.interval.overlaps(interval)]

    def next_start_after(self, value: datetime) -> datetime | None:
        """Return the earliest actual block start strictly after ``value``."""
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("value must be timezone-aware")
        after = _instant(value)
        starts = [
            item.interval.start for item in self._items if _instant(item.interval.start) > after
        ]
        if not starts:
            return None
        return min(starts, key=_instant)
