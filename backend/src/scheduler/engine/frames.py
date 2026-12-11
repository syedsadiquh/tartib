"""Planning-day frames and the office-hours task gate (03-engine §6.1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

from scheduler.engine.timeutil import IntervalSet, ceil_to_grid, daterange, local_date, local_dt
from scheduler.engine.types import Interval, PlanInput


@dataclass(frozen=True, slots=True)
class DayFrames:
    """The local planning days, their block/office intervals, and outer window."""

    days: tuple[date, ...]
    frames: tuple[tuple[date, Interval], ...]
    offices: tuple[tuple[date, Interval | None], ...]
    window_start: datetime
    window_end: datetime

    def frame_for(self, day: date) -> Interval:
        for frame_day, frame in self.frames:
            if frame_day == day:
                return frame
        raise KeyError(day)

    def office_for(self, day: date) -> Interval | None:
        for office_day, office in self.offices:
            if office_day == day:
                return office
        raise KeyError(day)


def _frame_interval(
    day: date,
    earliest: time,
    latest: time,
    tz: tzinfo,
) -> Interval:
    start = local_dt(day, earliest, tz)
    end = local_dt(day, latest, tz)
    if end <= start:
        end = local_dt(day + timedelta(days=1), latest, tz)
    return Interval(start, end)


def build_frames(inp: PlanInput) -> DayFrames:
    """Build the configured local-day frames, applying date-specific overrides."""
    settings = inp.settings
    first_day = local_date(inp.now, settings.tz)
    days = tuple(
        daterange(first_day, first_day + timedelta(days=settings.planning_window_days - 1))
    )
    overrides = {override.date: override for override in inp.day_overrides}
    frames: dict[date, Interval] = {}
    offices: dict[date, Interval | None] = {}

    for day in days:
        rule = settings.day_rules[day.isoweekday()]
        override = overrides.get(day)
        earliest = (
            override.earliest_block
            if override and override.earliest_block is not None
            else rule.earliest_block
        )
        latest = (
            override.latest_block_end
            if override and override.latest_block_end is not None
            else rule.latest_block_end
        )
        frames[day] = _frame_interval(day, earliest, latest, settings.tz)
        offices[day] = (
            Interval(
                local_dt(day, rule.office[0], settings.tz),
                local_dt(day, rule.office[1], settings.tz),
            )
            if rule.office is not None
            else None
        )

    now_ceil = ceil_to_grid(inp.now, settings.slot_granularity_min, settings.tz)
    return DayFrames(
        days=days,
        frames=tuple(frames.items()),
        offices=tuple(offices.items()),
        window_start=now_ceil,
        window_end=frames[days[-1]].end,
    )


def task_allowed(
    inp: PlanInput,
    frames: DayFrames,
    day: date,
    effort_key: str,
) -> IntervalSet:
    """Return this task's frame after now and office-hours exclusions."""
    frame = frames.frame_for(day)
    start = max(frame.start, frames.window_start)
    allowed = IntervalSet()
    if start < frame.end:
        allowed.add(Interval(start, frame.end))

    precedence = inp.settings.precedence
    office_rank = precedence.index("office_hours") if "office_hours" in precedence else None
    task_rank = precedence.index("tasks") if "tasks" in precedence else None
    gate_active = office_rank is not None and task_rank is not None and office_rank < task_rank
    office = frames.office_for(day)
    if (
        gate_active
        and not inp.settings.office_allowed_by_effort.get(effort_key, False)
        and office is not None
    ):
        allowed.subtract(office)
    return allowed
