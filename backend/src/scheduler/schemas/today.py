"""Today and Week read model response shapes (BE-17)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class BlockOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    kind: Literal["meeting", "prayer", "qada", "habit", "task_chunk", "pinned"]
    title: str
    start: datetime
    end: datetime
    minutes: int
    ref_type: str
    ref_id: UUID
    calendar_color: str
    effort_key: str | None = None
    priority_key: str | None = None
    state: str
    pinned: bool
    compressed_from: int | None = None
    chunk_index: int | None = None
    chunk_count: int | None = None
    overflow: bool = False
    why: list[str] = []
    is_ai: bool = False
    is_auto: bool = False
    subtitle: str = ""
    rule: str | None = None


class CurrentBlockOut(BlockOut):
    progress_min: int
    actions: list[str]


class TodayStatsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    planned_min: int
    done_min: int
    left_min: int
    slack_min: int


class NextPrayerOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    start: datetime
    countdown_min: int
    progress_pct: int


class HabitTodayOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    habit_id: UUID
    name: str
    state: str
    planned_min: int
    actual_min: int
    streak: int
    warning: str | None


class EngineNoticeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str
    title: str
    detail: str
    ts: datetime


class PlanBadgeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposed_run_id: UUID | None
    ask_count: int
    safe_count: int


class ProposalBlockOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    change_id: str
    kind: Literal["create", "move", "resize", "delete"]
    classification: Literal["safe", "ask"]
    title: str
    ref_type: str
    ref_id: UUID
    task_id: UUID | None = None
    block_kind: str
    calendar_color: str
    from_interval: dict[str, datetime] | None = None
    to_interval: dict[str, datetime] | None = None
    rule: str
    reason: str
    why: list[str]
    requires: list[str]
    actions: list[str]


class TodayOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    now: datetime
    stats: TodayStatsOut
    current_block: CurrentBlockOut | None
    next_prayer: NextPrayerOut | None
    timeline: list[BlockOut]
    habits_today: list[HabitTodayOut]
    engine_notices: list[EngineNoticeOut]
    up_next: list[BlockOut]
    plan: PlanBadgeOut
    flags_count: int
    proposals: list[ProposalBlockOut]


class WeekDayOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    label: str
    planned_min: int
    done_min: int
    deadlines: int
    overload: dict[str, int] | None
    blocks: list[BlockOut]


class WeekOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: list[WeekDayOut]
    total_planned_min: int
    proposals: list[ProposalBlockOut]
