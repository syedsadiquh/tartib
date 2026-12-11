"""Mutable, per-run work state shared by the pure planning phases."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from scheduler.engine.frames import DayFrames, build_frames
from scheduler.engine.occupancy import Occupancy
from scheduler.engine.types import (
    Flag,
    HabitResult,
    LogEntry,
    PlanInput,
    PlannedBlock,
    PrayerResult,
    TaskResult,
)


@dataclass(slots=True)
class State:
    """Only mutable accumulators for one deterministic plan run."""

    inp: PlanInput
    frames: DayFrames = field(init=False)
    occupancy: Occupancy = field(init=False)
    flags: list[Flag] = field(default_factory=list)
    log: list[LogEntry] = field(default_factory=list)
    planned_blocks: list[PlannedBlock] = field(default_factory=list)
    prayer_results: list[PrayerResult] = field(default_factory=list)
    habit_results: list[HabitResult] = field(default_factory=list)
    task_results: list[TaskResult] = field(default_factory=list)
    logged_pinned_ids: set[UUID] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.frames = build_frames(self.inp)
        self.occupancy = Occupancy()
