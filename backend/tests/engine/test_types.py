"""The engine's data types and the invariant stub (EN-01, 03-engine §4).

A naive datetime is the bug that silently shifts every block by the tz offset, so
every constructor rejects one — and the check has to work for each datetime field,
including the optional and per-task ones.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from scheduler.engine import (
    CurrentBlock,
    DayFrameRule,
    EngineInvariantError,
    EngineSettings,
    FixedBlock,
    Flag,
    Interval,
    Meeting,
    PlanInput,
    PlannedBlock,
    PlanOutput,
    PrayerDay,
    PrayerResult,
    PrayerRule,
    RuleCode,
    TaskIn,
)
from scheduler.engine.invariants import check

AWARE = datetime(2026, 11, 27, 13, 0, tzinfo=UTC)
NAIVE = datetime(2026, 11, 27, 13, 0)
IST = ZoneInfo("Asia/Kolkata")
TASK_ID = uuid4()


def _settings(**overrides: object) -> EngineSettings:
    defaults: dict[str, object] = {
        "tz": IST,
        "precedence": (
            "meetings",
            "prayers",
            "office_hours",
            "pinned",
            "habits",
            "tasks",
            "backlog",
        ),
        "planning_window_days": 14,
        "slot_granularity_min": 5,
        "min_chunk_min": 30,
        "max_chunk_min": 180,
        "buffers_by_effort": {"high": 15, "medium": 10, "low": 0},
        "office_allowed_by_effort": {"high": False, "medium": True, "low": True},
        "placement_order": "earliest_first",
        "day_rules": {
            day: DayFrameRule(
                weekday=day,
                office=(time(10, 0), time(18, 30)) if day <= 5 else None,
                earliest_block=time(5, 0),
                latest_block_end=time(23, 0),
            )
            for day in range(1, 8)
        },
        "prayer_rules": {
            name: PrayerRule(name=name, enabled=True, duration_min=30, edge_min=10)
            for name in ("fajr", "dhuhr", "jummah", "asr", "maghrib", "isha")
        },
        "qada_cap_per_day": 5,
        "qada_gap_min": 0,
        "meeting_gap_min": 5,
        "jummah_overrides_dhuhr": True,
        "auto_apply_safe": True,
        "auto_apply_creates": "when_safe",
        "safe_create_lead_min": 60,
        "ask_before_cross_day_moves": True,
    }
    defaults.update(overrides)
    return EngineSettings(**defaults)  # type: ignore[arg-type]


def _prayer_day(**overrides: object) -> PrayerDay:
    defaults: dict[str, object] = {
        "instance_id": uuid4(),
        "date": date(2026, 11, 27),
        "name": "fajr",
        "anchor": AWARE,
        "window_start": AWARE - timedelta(minutes=10),
        "window_end": AWARE + timedelta(minutes=50),
        "state": "normal",
        "prayed_at": None,
        "drift_flag": False,
        "drift_min": None,
    }
    defaults.update(overrides)
    return PrayerDay(**defaults)  # type: ignore[arg-type]


def _task(**overrides: object) -> TaskIn:
    defaults: dict[str, object] = {
        "id": TASK_ID,
        "title": "Write report",
        "state": "active",
        "remaining_min": 60,
        "priority_rank": 2,
        "has_calendar": True,
        "deadline": None,
        "effort_key": "medium",
        "split_behaviour": "auto",
        "unit_minutes": (),
        "min_chunk_min": None,
        "deferred_until": None,
        "depends_on": (),
        "done_dependency_ids": frozenset(),
        "previously_flagged": False,
        "created_at": AWARE,
        "archived": False,
    }
    defaults.update(overrides)
    return TaskIn(**defaults)  # type: ignore[arg-type]


def _plan_input(**overrides: object) -> PlanInput:
    defaults: dict[str, object] = {
        "now": AWARE,
        "settings": _settings(),
        "day_overrides": (),
        "meetings": (),
        "prayers": (),
        "fixed": (),
        "habits": (),
        "tasks": (),
        "hints": (),
    }
    defaults.update(overrides)
    return PlanInput(**defaults)  # type: ignore[arg-type]


# ---------------------------------------------------------------- time


def test_interval_minutes_are_whole_minutes() -> None:
    interval = Interval(start=AWARE, end=AWARE + timedelta(minutes=90, seconds=30))

    assert interval.minutes() == 90


def test_interval_is_half_open_and_ordered() -> None:
    first = Interval(start=AWARE, end=AWARE + timedelta(hours=1))
    second = Interval(start=AWARE + timedelta(hours=2), end=AWARE + timedelta(hours=3))

    assert first < second
    # Equal bounds are legal (an empty interval), reversed bounds are not.
    assert Interval(start=AWARE, end=AWARE).minutes() == 0
    with pytest.raises(ValueError):
        Interval(start=AWARE, end=AWARE - timedelta(minutes=1))


# ---------------------------------------------------------------- tz-awareness

NAIVE_CASES: list[tuple[str, object]] = [
    ("Interval.start", lambda dt: Interval(start=dt, end=AWARE + timedelta(hours=1))),
    ("Interval.end", lambda dt: Interval(start=AWARE, end=dt)),
    ("Meeting.start", lambda dt: Meeting(id="evm-1", start=dt, end=AWARE, summary="Standup")),
    ("Meeting.end", lambda dt: Meeting(id="evm-1", start=AWARE, end=dt, summary="Standup")),
    ("PrayerDay.anchor", lambda dt: _prayer_day(anchor=dt)),
    ("PrayerDay.window_start", lambda dt: _prayer_day(window_start=dt)),
    ("PrayerDay.window_end", lambda dt: _prayer_day(window_end=dt)),
    ("PrayerDay.prayed_at", lambda dt: _prayer_day(prayed_at=dt)),
    (
        "FixedBlock.start",
        lambda dt: FixedBlock(
            placement_id=uuid4(),
            kind="pinned",
            ref_type="task",
            ref_id=TASK_ID,
            block_kind="task_chunk",
            start=dt,
            end=AWARE,
            effort_key=None,
            title="Write report",
        ),
    ),
    (
        "FixedBlock.end",
        lambda dt: FixedBlock(
            placement_id=uuid4(),
            kind="frozen",
            ref_type="habit",
            ref_id=uuid4(),
            block_kind="habit",
            start=AWARE,
            end=dt,
            effort_key=None,
            title="Gym",
        ),
    ),
    (
        "CurrentBlock.start",
        lambda dt: CurrentBlock(
            placement_id=uuid4(),
            ref_type="task",
            ref_id=TASK_ID,
            group_key="task:1",
            block_kind="task_chunk",
            start=dt,
            end=AWARE,
            calendar_hint=None,
            title="Write report",
        ),
    ),
    (
        "PlannedBlock.end",
        lambda dt: PlannedBlock(
            group_key="task:1",
            block_kind="task_chunk",
            ref_type="task",
            ref_id=TASK_ID,
            occurrence_date=None,
            start=AWARE,
            end=dt,
            title="Write report",
            rule=RuleCode.TASK_PLACED,
            why=(),
            meta={},
        ),
    ),
    (
        "Flag.deadline",
        lambda dt: Flag(
            code=RuleCode.TASK_OVERFLOW,
            subject_type="task",
            subject_id=TASK_ID,
            title="Write report",
            detail="",
            deadline=dt,
        ),
    ),
    (
        "PrayerResult.start",
        lambda dt: PrayerResult(
            instance_id=uuid4(), state="normal", start=dt, end=AWARE, qada_index=None
        ),
    ),
    ("TaskIn.created_at", lambda dt: replace(_task(), created_at=dt)),
    ("TaskIn.deadline", lambda dt: replace(_task(), deadline=dt)),
    ("PlanInput.now", lambda dt: _plan_input(now=dt)),
]


@pytest.mark.parametrize(("label", "build"), NAIVE_CASES, ids=[case[0] for case in NAIVE_CASES])
def test_a_naive_datetime_raises(label: str, build: object) -> None:
    with pytest.raises(ValueError):
        build(NAIVE)  # type: ignore[operator]


@pytest.mark.parametrize(("label", "build"), NAIVE_CASES, ids=[case[0] for case in NAIVE_CASES])
def test_an_aware_datetime_is_accepted(label: str, build: object) -> None:
    build(AWARE + timedelta(minutes=5))  # type: ignore[operator]  # must not raise


def test_optional_datetimes_may_be_none() -> None:
    flag = Flag(
        code=RuleCode.TASK_NO_SLOT,
        subject_type="task",
        subject_id=TASK_ID,
        title="Write report",
        detail="",
    )

    assert _task().deadline is None
    assert _prayer_day().prayed_at is None
    assert flag.deadline is None


def test_plan_input_defaults_to_no_released_time() -> None:
    assert _plan_input().released == ()


def test_released_time_uses_aware_intervals() -> None:
    released = (Interval(start=AWARE, end=AWARE + timedelta(minutes=30)),)

    assert _plan_input(released=released).released == released


# ---------------------------------------------------------------- invariants stub


def test_the_invariant_error_carries_its_code_and_detail() -> None:
    error = EngineInvariantError("PRAYER_OVERLAP", "fajr overlaps a meeting")

    assert error.code == "PRAYER_OVERLAP"
    assert error.detail == "fajr overlaps a meeting"
    assert str(error) == "PRAYER_OVERLAP: fajr overlaps a meeting"


def test_check_is_a_no_op_until_en_12() -> None:
    out = PlanOutput(blocks=(), flags=(), log=(), tasks=(), habits=(), prayers=())

    assert check(out, _plan_input()) is None
