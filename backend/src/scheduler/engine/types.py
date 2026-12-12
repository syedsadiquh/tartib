"""The engine's data types (03-engine §4) — frozen, stdlib-only, tz-aware.

Nothing here reads the clock, the database or the settings table: the service
projects ``AppSettings`` into :class:`EngineSettings` and hands the engine a plain
:class:`PlanInput`. That is what makes a plan run reproducible from its
``input_hash``.

Every datetime crossing this boundary must be tz-aware; a naive one is a service
bug that would silently shift blocks by 5h30 in IST, so the constructors raise
instead (:class:`ValueError`, not ``assert`` — ``python -O`` strips asserts).

``Interval`` also lives here (§5.1) because :class:`PlanInput` carries released
intervals; EN-02 adds its set algebra in ``timeutil.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from functools import lru_cache
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from scheduler.engine.rules import RuleCode


def _require_aware(name: str, value: datetime | None) -> None:
    """Reject naive datetimes — ``utcoffset() is None`` catches a bare tzinfo too."""
    if value is None:
        return
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware, got {value.isoformat()}")


# ---------- time ----------


@lru_cache(maxsize=4096)
def _utc_cached(value: datetime, fold: int) -> datetime:
    return value.astimezone(UTC)


def utc(value: datetime) -> datetime:
    """The absolute instant of a tz-aware datetime.

    Memoised because a plan converts the same few hundred datetimes hundreds of
    thousands of times and ``astimezone`` dominated the 60-task benchmark (NFR-7).
    ``fold`` is a second key: two datetimes that differ only by it compare and hash
    equal but resolve to different instants, so a fold-less key would hand back the
    wrong instant inside a DST fall-back. Callers pass ``Interval`` fields, which
    ``Interval.__post_init__`` has already checked for awareness.
    """
    return _utc_cached(value, value.fold)


@dataclass(frozen=True, slots=True, order=True)
class Interval:
    """Half-open ``[start, end)`` in absolute time (03-engine §5.1)."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        _require_aware("Interval.start", self.start)
        _require_aware("Interval.end", self.end)
        if self.end < self.start:
            raise ValueError(f"Interval.end precedes start: {self.start} → {self.end}")

    def minutes(self) -> int:
        return int((utc(self.end) - utc(self.start)).total_seconds() // 60)

    def overlaps(self, other: Interval) -> bool:
        """Whether the half-open intervals share any absolute time."""
        start = utc(self.start)
        end = utc(self.end)
        other_start = utc(other.start)
        other_end = utc(other.end)
        return start < other_end and other_start < end

    def contains(self, other: Interval) -> bool:
        """Whether ``other`` is wholly inside this half-open interval."""
        return utc(self.start) <= utc(other.start) and utc(other.end) <= utc(self.end)

    def intersect(self, other: Interval) -> Interval | None:
        """Return the positive-length intersection, or ``None`` when disjoint."""
        start = self.start if utc(self.start) >= utc(other.start) else other.start
        end = self.end if utc(self.end) <= utc(other.end) else other.end
        if utc(start) >= utc(end):
            return None
        return Interval(start, end)


# ---------- settings projection (built by the service from AppSettings) ----------


@dataclass(frozen=True, slots=True)
class DayFrameRule:
    """One weekday's frame: office window plus the outer block bounds."""

    weekday: int  # 1..7
    office: tuple[time, time] | None
    earliest_block: time
    latest_block_end: time


@dataclass(frozen=True, slots=True)
class PrayerRule:
    """The parts of a prayer the engine needs; windows arrive per day."""

    name: str  # fajr|dhuhr|jummah|asr|maghrib|isha
    enabled: bool
    duration_min: int
    edge_min: int


@dataclass(frozen=True, slots=True)
class EngineSettings:
    """Projection of ``AppSettings`` — the engine never reads the table itself."""

    tz: ZoneInfo
    precedence: tuple[str, ...]  # 7 keys, 'backlog' last
    planning_window_days: int
    slot_granularity_min: int
    min_chunk_min: int
    max_chunk_min: int
    buffers_by_effort: Mapping[str, int]  # effort_key -> minutes
    office_allowed_by_effort: Mapping[str, bool]
    placement_order: str  # earliest_first|deadline_first
    day_rules: Mapping[int, DayFrameRule]
    prayer_rules: Mapping[str, PrayerRule]
    qada_cap_per_day: int
    qada_gap_min: int
    meeting_gap_min: int
    jummah_overrides_dhuhr: bool
    auto_apply_safe: bool
    auto_apply_creates: str  # when_safe|never (D-14)
    safe_create_lead_min: int
    ask_before_cross_day_moves: bool


# ---------- input ----------


@dataclass(frozen=True, slots=True)
class DayOverride:
    """A per-day change of the block bounds (BE-16)."""

    date: date
    earliest_block: time | None
    latest_block_end: time | None


@dataclass(frozen=True, slots=True)
class Meeting:
    """A literal from Google Calendar — the engine places nothing around it."""

    id: str  # external_event.id
    start: datetime
    end: datetime
    summary: str

    def __post_init__(self) -> None:
        _require_aware("Meeting.start", self.start)
        _require_aware("Meeting.end", self.end)


@dataclass(frozen=True, slots=True)
class PrayerDay:
    """One prayer instance's inputs; the service computes the times (BE-12)."""

    instance_id: UUID
    date: date
    name: str
    anchor: datetime  # preferred start
    window_start: datetime
    window_end: datetime
    state: str  # normal|shifted|qada|prayed (current DB state)
    prayed_at: datetime | None
    drift_flag: bool
    drift_min: int | None

    def __post_init__(self) -> None:
        _require_aware("PrayerDay.anchor", self.anchor)
        _require_aware("PrayerDay.window_start", self.window_start)
        _require_aware("PrayerDay.window_end", self.window_end)
        _require_aware("PrayerDay.prayed_at", self.prayed_at)


@dataclass(frozen=True, slots=True)
class FixedBlock:
    """A pinned or frozen existing placement: a literal the engine must respect."""

    placement_id: UUID
    kind: str  # pinned|frozen
    ref_type: str  # task|habit|prayer
    ref_id: UUID
    block_kind: str  # task_chunk|habit|prayer|qada
    start: datetime
    end: datetime
    effort_key: str | None  # for buffer after task chunks
    title: str

    def __post_init__(self) -> None:
        _require_aware("FixedBlock.start", self.start)
        _require_aware("FixedBlock.end", self.end)


@dataclass(frozen=True, slots=True)
class OccurrenceIn:
    """One habit occurrence as stored, keyed by its local date."""

    date: date
    state: str  # scheduled|done|skipped|missed
    occurrence_id: UUID | None


@dataclass(frozen=True, slots=True)
class HabitIn:
    """A habit and everything the engine knows about it this week."""

    id: UUID
    name: str
    weekdays: frozenset[int]
    ideal_min: int
    min_min: int
    not_before: time
    not_after: time
    ideal_time: time | None
    priority_rank: int  # higher = more important
    compressible: bool  # already False when min == ideal
    active_from: date
    state: str  # active|ended|archived (non-active → no occurrences)
    occurrences: Mapping[date, OccurrenceIn]


@dataclass(frozen=True, slots=True)
class TaskIn:
    """A task with its remaining work; ``None`` marks a field the user must fill."""

    id: UUID
    title: str
    state: str
    remaining_min: int | None  # None if est missing
    priority_rank: int | None  # None if missing
    has_calendar: bool
    deadline: datetime | None
    effort_key: str
    split_behaviour: str  # atomic|subtasks|auto
    unit_minutes: tuple[int, ...]  # remaining undone subtask weights (subtasks mode)
    min_chunk_min: int | None  # per-task override
    deferred_until: date | None
    depends_on: tuple[UUID, ...]
    done_dependency_ids: frozenset[UUID]  # deps that are done
    previously_flagged: bool
    created_at: datetime
    archived: bool

    def __post_init__(self) -> None:
        _require_aware("TaskIn.deadline", self.deadline)
        _require_aware("TaskIn.created_at", self.created_at)


@dataclass(frozen=True, slots=True)
class CurrentBlock:
    """An engine-owned, non-pinned placement that starts at or after ``now``.

    These are the previous run's slots; D-10 lets the engine keep them when they
    still fit instead of shuffling the week for no reason.
    """

    placement_id: UUID
    ref_type: str
    ref_id: UUID  # for habits ref_id = occurrence id; see group_key (§8.1)
    group_key: str
    block_kind: str
    start: datetime
    end: datetime
    calendar_hint: str | None
    title: str

    def __post_init__(self) -> None:
        _require_aware("CurrentBlock.start", self.start)
        _require_aware("CurrentBlock.end", self.end)


@dataclass(frozen=True, slots=True)
class PlanInput:
    """One plan run's complete, immutable input (its hash identifies the run)."""

    now: datetime
    settings: EngineSettings
    day_overrides: tuple[DayOverride, ...]
    meetings: tuple[Meeting, ...]
    prayers: tuple[PrayerDay, ...]
    fixed: tuple[FixedBlock, ...]  # pinned + frozen
    habits: tuple[HabitIn, ...]
    tasks: tuple[TaskIn, ...]
    hints: tuple[CurrentBlock, ...]  # previous engine placements (D-10)
    released: tuple[Interval, ...] = ()  # time the user just freed (D-14 rule 6)

    def __post_init__(self) -> None:
        _require_aware("PlanInput.now", self.now)


# ---------- output ----------


@dataclass(frozen=True, slots=True)
class PlannedBlock:
    """A block the engine wants to exist, with the one rule code that explains it."""

    group_key: str  # §8.1
    block_kind: str  # prayer|qada|habit|task_chunk
    ref_type: str  # prayer|habit|task
    ref_id: UUID  # prayer_instance id | habit id | task id
    occurrence_date: date | None  # habits
    start: datetime
    end: datetime
    title: str
    rule: RuleCode
    why: tuple[str, ...]  # bullets for the detail drawer
    meta: Mapping[str, Any]  # chunk_index, chunk_count, compressed_from, qada_index…

    def __post_init__(self) -> None:
        _require_aware("PlannedBlock.start", self.start)
        _require_aware("PlannedBlock.end", self.end)


@dataclass(frozen=True, slots=True)
class Flag:
    """A decision the user must see — never a silent drop.

    The optional numbers are the overload levers' inputs (OVL-1): how much was
    needed, how much was placed, and what shrinking could buy.
    """

    code: RuleCode
    subject_type: str  # task|habit|prayer|placement
    subject_id: UUID
    title: str
    detail: str
    needed_min: int | None = None
    placed_min: int | None = None
    available_before_shrink_min: int | None = None
    shrink_gained_min: int | None = None
    short_min: int | None = None
    deadline: datetime | None = None
    levers: tuple[str, ...] = ()  # push_deadline|skip_habit|make_time|reduce_task
    blocked_by: tuple[UUID, ...] = ()  # dependency chain or pinned placement ids

    def __post_init__(self) -> None:
        _require_aware("Flag.deadline", self.deadline)


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One line of the engine log (BE-18); ``effect`` is the machine-readable delta."""

    rule: RuleCode
    subject_type: str
    subject_id: UUID
    title: str
    detail: str
    effect: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class TaskResult:
    """What happened to one task this run."""

    task_id: UUID
    status: str  # placed|partial|unplaced|blocked|skipped_state|deferred
    placed_min: int
    short_min: int


@dataclass(frozen=True, slots=True)
class HabitResult:
    """What happened to one habit occurrence this run."""

    habit_id: UUID
    date: date
    planned_min: int | None  # None = not placed
    compressed_min: int  # ideal - planned (fit or shrink), 0 if none


@dataclass(frozen=True, slots=True)
class PrayerResult:
    """What happened to one prayer instance this run."""

    instance_id: UUID
    state: str  # normal|shifted|qada|prayed
    start: datetime
    end: datetime
    qada_index: int | None

    def __post_init__(self) -> None:
        _require_aware("PrayerResult.start", self.start)
        _require_aware("PrayerResult.end", self.end)


@dataclass(frozen=True, slots=True)
class PlanOutput:
    """The run's blocks, flags, log and per-item results — deterministically sorted."""

    blocks: tuple[PlannedBlock, ...]  # sorted by (start, group_key)
    flags: tuple[Flag, ...]  # sorted by (code, subject_id)
    log: tuple[LogEntry, ...]
    tasks: tuple[TaskResult, ...]
    habits: tuple[HabitResult, ...]
    prayers: tuple[PrayerResult, ...]


@dataclass(frozen=True, slots=True)
class Change:
    """One stable diff decision between the current calendar and the new plan."""

    id: str
    kind: str  # create|move|resize|delete
    group_key: str
    ref_type: str
    ref_id: UUID
    placement_id: UUID | None
    block_kind: str
    title: str
    from_interval: Interval | None
    to_interval: Interval | None
    cross_day: bool
    delta_min: int
    rule: RuleCode
    reason: str
    why: tuple[str, ...]
    classification: str  # safe|ask
    requires: tuple[str, ...]
    meta: Mapping[str, Any]
