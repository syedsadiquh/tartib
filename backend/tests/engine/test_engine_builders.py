from __future__ import annotations

from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine.types import EngineSettings
from scheduler.seed import defaults as D


def test_settings_builder_uses_seed_backed_defaults() -> None:
    config = settings()

    assert isinstance(config, EngineSettings)
    assert config.tz == ZoneInfo(D.DEFAULT_TIMEZONE)
    assert config.precedence == D.PRECEDENCE_ORDER
    assert config.planning_window_days == D.PLANNING_WINDOW_DAYS
    assert config.slot_granularity_min == D.SLOT_GRANULARITY_MIN
    assert config.min_chunk_min == D.MIN_CHUNK_MIN
    assert config.max_chunk_min == D.MAX_CHUNK_MIN
    assert config.buffers_by_effort == D.BUFFERS_BY_EFFORT
    assert config.office_allowed_by_effort == {
        str(row["key"]): bool(row["meta"]["office_hours_allowed"])
        for row in D.VOCAB_SEED
        if row["kind"] == "effort"
    }
    assert config.day_rules[1].office == (D.OFFICE_START, D.OFFICE_END)
    assert config.day_rules[6].office is None
    assert config.day_rules[1].earliest_block == D.WORKING_DAY_EARLIEST
    assert config.day_rules[1].latest_block_end == D.WORKING_DAY_LATEST_END
    assert config.prayer_rules["fajr"].duration_min == D.PRAYER_DEFAULTS[0]["duration_min"]
    assert config.prayer_rules["fajr"].edge_min == D.PRAYER_WINDOW_EDGE_MIN
    assert config.qada_cap_per_day == D.QADA_CAP_PER_DAY
    assert config.qada_gap_min == D.QADA_GAP_MIN
    assert config.meeting_gap_min == D.MEETING_GAP_MIN
    assert config.jummah_overrides_dhuhr == D.JUMMAH_OVERRIDES_DHUHR
    assert config.auto_apply_safe == D.AUTO_APPLY_SAFE
    assert config.auto_apply_creates == D.AUTO_APPLY_CREATES
    assert config.safe_create_lead_min == D.SAFE_CREATE_LEAD_MIN
    assert config.ask_before_cross_day_moves == D.ASK_BEFORE_CROSS_DAY_MOVES


def test_settings_builder_applies_overrides_without_changing_defaults() -> None:
    baseline = settings()
    overridden = settings(slot_granularity_min=15)

    assert baseline.slot_granularity_min == D.SLOT_GRANULARITY_MIN
    assert overridden.slot_granularity_min == 15


def test_input_builder_builds_all_planned_input_kinds_deterministically() -> None:
    now = at("2026-11-27 13:00")
    builder = InputBuilder().now(now)
    builder.meeting(at("2026-11-27 14:00"), at("2026-11-27 15:00"), summary="Class")
    builder.prayer()
    builder.habit(name="Quran", ideal_min=30)
    builder.task(title="Study", remaining_min=60)
    builder.pinned(at("2026-11-27 16:00"), at("2026-11-27 16:30"), title="Pinned")
    builder.frozen(at("2026-11-27 17:00"), at("2026-11-27 17:30"), title="Frozen")
    result = builder.build()

    assert result.now == now
    assert result.settings == settings()
    assert len(result.meetings) == 1
    assert result.meetings[0].summary == "Class"
    assert len(result.prayers) == 1
    assert result.prayers[0].date == date(2026, 11, 27)
    assert len(result.habits) == 1
    assert len(result.tasks) == 1
    assert len(result.fixed) == 2
    assert [block.kind for block in result.fixed] == ["pinned", "frozen"]
    assert len({result.prayers[0].instance_id, result.habits[0].id, result.tasks[0].id}) == 3
    assert result.day_overrides == ()
    assert result.hints == ()
    assert result.released == ()


def test_at_parses_naive_fixture_time_in_supplied_zone() -> None:
    zone = ZoneInfo("UTC")
    assert at("2026-11-27 13:00", zone).tzinfo == zone
    assert at("2026-11-27 13:00+00:00", ZoneInfo(D.DEFAULT_TIMEZONE)).tzinfo == ZoneInfo(
        D.DEFAULT_TIMEZONE
    )


def test_fixed_builders_keep_reference_metadata_and_generated_ids() -> None:
    result = (
        InputBuilder()
        .pinned(at("2026-11-27 16:00"), at("2026-11-27 16:30"))
        .frozen(at("2026-11-27 17:00"), at("2026-11-27 17:30"))
        .build()
    )

    assert result.fixed[0].placement_id == UUID(int=2)
    assert result.fixed[0].ref_id == UUID(int=1)
    assert result.fixed[0].ref_type == "task"
    assert result.fixed[0].block_kind == "task_chunk"
    assert result.fixed[1].placement_id == UUID(int=4)
    assert result.fixed[1].ref_id == UUID(int=3)
