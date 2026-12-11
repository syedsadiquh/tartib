"""Deterministic builders for readable engine tests."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, tzinfo
from typing import Any, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from scheduler.engine.types import (
    CurrentBlock,
    DayFrameRule,
    EngineSettings,
    FixedBlock,
    HabitIn,
    Meeting,
    PlanInput,
    PrayerDay,
    PrayerRule,
    TaskIn,
)
from scheduler.seed import defaults as D
from scheduler.services.settings_models import (
    BlockRulesSettings,
    GeneralSettings,
    PrayerSettings,
    PrecedenceSettings,
    WorkingHoursSettings,
)


def at(value: str, tz: tzinfo | None = None) -> datetime:
    """Parse a fixture time; naive values are local to the supplied/default timezone."""
    zone = tz or ZoneInfo(D.DEFAULT_TIMEZONE)
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(tzinfo=zone)
    return parsed.astimezone(zone)


def settings(**overrides: Any) -> EngineSettings:
    """Build engine defaults from the same seed-backed models used by the seeder."""
    general = GeneralSettings()
    precedence = PrecedenceSettings()
    working_hours = WorkingHoursSettings()
    block_rules = BlockRulesSettings()
    prayers = PrayerSettings()

    day_rules = {
        weekday: DayFrameRule(
            weekday=weekday,
            office=(hours.office.start, hours.office.end) if hours.office is not None else None,
            earliest_block=hours.earliest_block,
            latest_block_end=hours.latest_block_end,
        )
        for weekday, hours in working_hours.days.items()
    }
    prayer_rules = {
        prayer.name: PrayerRule(
            name=prayer.name,
            enabled=prayer.enabled,
            duration_min=prayer.duration_min,
            edge_min=prayer.edge_min,
        )
        for prayer in prayers.prayers
    }
    office_allowed_by_effort = {
        str(row["key"]): bool(row["meta"]["office_hours_allowed"])
        for row in D.VOCAB_SEED
        if row["kind"] == "effort"
    }

    defaults = EngineSettings(
        tz=ZoneInfo(general.timezone),
        precedence=tuple(precedence.order),
        planning_window_days=block_rules.planning_window_days,
        slot_granularity_min=block_rules.slot_granularity_min,
        min_chunk_min=block_rules.min_chunk_min,
        max_chunk_min=block_rules.max_chunk_min,
        buffers_by_effort=dict(block_rules.buffers_by_effort),
        office_allowed_by_effort=office_allowed_by_effort,
        placement_order=block_rules.placement_order,
        day_rules=day_rules,
        prayer_rules=prayer_rules,
        qada_cap_per_day=prayers.qada_cap_per_day,
        qada_gap_min=prayers.qada_gap_min,
        meeting_gap_min=prayers.meeting_gap_min,
        jummah_overrides_dhuhr=prayers.jummah_overrides_dhuhr,
        auto_apply_safe=block_rules.auto_apply_safe,
        auto_apply_creates=block_rules.auto_apply_creates,
        safe_create_lead_min=block_rules.safe_create_lead_min,
        ask_before_cross_day_moves=block_rules.ask_before_cross_day_moves,
    )
    return replace(defaults, **overrides) if overrides else defaults


class InputBuilder:
    """Fluent, deterministic ``PlanInput`` builder for engine test cases."""

    def __init__(
        self,
        *,
        now: datetime | str | None = None,
        engine_settings: EngineSettings | None = None,
    ) -> None:
        self._now = at(now) if isinstance(now, str) else now or at("2026-11-27 13:00")
        self._settings = engine_settings or settings()
        self._next_id = 1
        self._meetings: list[Meeting] = []
        self._prayers: list[PrayerDay] = []
        self._fixed_blocks: list[FixedBlock] = []
        self._habits: list[HabitIn] = []
        self._tasks: list[TaskIn] = []
        self._hints: list[CurrentBlock] = []

    def _id(self) -> UUID:
        value = UUID(int=self._next_id)
        self._next_id += 1
        return value

    def now(self, value: datetime | str) -> Self:
        self._now = at(value) if isinstance(value, str) else value
        return self

    def meeting(
        self,
        start: datetime,
        end: datetime,
        *,
        summary: str = "Meeting",
        id: str | None = None,
    ) -> Self:
        event_id = id or f"meeting-{len(self._meetings) + 1}"
        self._meetings.append(Meeting(id=event_id, start=start, end=end, summary=summary))
        return self

    def prayer(self, **overrides: Any) -> Self:
        anchor = at("2026-11-27 05:15")
        values: dict[str, Any] = {
            "instance_id": self._id(),
            "date": anchor.date(),
            "name": "fajr",
            "anchor": anchor,
            "window_start": at("2026-11-27 05:05"),
            "window_end": at("2026-11-27 06:05"),
            "state": "normal",
            "prayed_at": None,
            "drift_flag": False,
            "drift_min": None,
        }
        values.update(overrides)
        self._prayers.append(PrayerDay(**values))
        return self

    def habit(self, **overrides: Any) -> Self:
        values: dict[str, Any] = {
            "id": self._id(),
            "name": "Habit",
            "weekdays": frozenset({self._now.isoweekday()}),
            "ideal_min": 60,
            "min_min": D.HABIT_MIN_MIN,
            "not_before": D.HABIT_NOT_BEFORE,
            "not_after": D.HABIT_NOT_AFTER,
            "ideal_time": None,
            "priority_rank": 2,
            "compressible": D.HABIT_COMPRESSIBLE,
            "active_from": self._now.date(),
            "state": "active",
            "occurrences": {},
        }
        values.update(overrides)
        self._habits.append(HabitIn(**values))
        return self

    def task(self, **overrides: Any) -> Self:
        values: dict[str, Any] = {
            "id": self._id(),
            "title": "Task",
            "state": "active",
            "remaining_min": 30,
            "priority_rank": 1,
            "has_calendar": True,
            "deadline": None,
            "effort_key": D.TASK_EFFORT_KEY,
            "split_behaviour": D.TASK_SPLIT_KEY,
            "unit_minutes": (),
            "min_chunk_min": None,
            "deferred_until": None,
            "depends_on": (),
            "done_dependency_ids": frozenset(),
            "previously_flagged": False,
            "created_at": self._now,
            "archived": False,
        }
        values.update(overrides)
        self._tasks.append(TaskIn(**values))
        return self

    def pinned(self, start: datetime, end: datetime, **overrides: Any) -> Self:
        return self._fixed("pinned", start, end, **overrides)

    def frozen(self, start: datetime, end: datetime, **overrides: Any) -> Self:
        return self._fixed("frozen", start, end, **overrides)

    def _fixed(self, kind: str, start: datetime, end: datetime, **overrides: Any) -> Self:
        ref_id = self._id()
        values: dict[str, Any] = {
            "placement_id": self._id(),
            "kind": kind,
            "ref_type": "task",
            "ref_id": ref_id,
            "block_kind": "task_chunk",
            "start": start,
            "end": end,
            "effort_key": D.TASK_EFFORT_KEY,
            "title": kind.title(),
        }
        values.update(overrides)
        self._fixed_blocks.append(FixedBlock(**values))
        return self

    def build(self) -> PlanInput:
        return PlanInput(
            now=self._now,
            settings=self._settings,
            day_overrides=(),
            meetings=tuple(self._meetings),
            prayers=tuple(self._prayers),
            fixed=tuple(self._fixed_blocks),
            habits=tuple(self._habits),
            tasks=tuple(self._tasks),
            hints=tuple(self._hints),
        )
