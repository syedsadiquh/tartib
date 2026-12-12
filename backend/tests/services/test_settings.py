"""BE-05 validated settings reads and engine projection."""

from __future__ import annotations

from datetime import time
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from scheduler.engine.types import DayFrameRule, EngineSettings, PrayerRule
from scheduler.models import OWNER_ID, AppSetting
from scheduler.seed import defaults as D
from scheduler.seed.seeder import seed
from scheduler.services.settings import (
    AppSettings,
    SettingsValidationError,
    VocabularyEntry,
    clear_settings_cache,
    engine_settings,
    get_settings,
)
from scheduler.services.settings_models import SECTION_MODELS, section_defaults


def test_get_settings_validates_all_sections_and_memoizes_per_session(db_session: Session) -> None:
    seed(db_session)

    first = get_settings(db_session)
    second = get_settings(db_session)

    assert first is second
    assert first.general.timezone == D.DEFAULT_TIMEZONE
    assert set(SECTION_MODELS) == set(AppSettings.model_fields) - {"vocabulary"}
    assert {item.kind for item in first.vocabulary} == {
        "subject",
        "priority",
        "effort",
        "split_mode",
    }


def test_get_settings_reports_the_invalid_section(db_session: Session) -> None:
    seed(db_session)
    row = db_session.get(AppSetting, (OWNER_ID, "general"))
    assert row is not None
    row.data = {"timezone": 9}
    db_session.flush()

    with pytest.raises(SettingsValidationError, match="settings section 'general'"):
        get_settings(db_session)


def test_clear_settings_cache_reloads_changes_in_the_same_session(db_session: Session) -> None:
    seed(db_session)
    current = get_settings(db_session)
    row = db_session.get(AppSetting, (OWNER_ID, "general"))
    assert row is not None
    row.data = {**row.data, "timezone": "UTC"}
    db_session.flush()

    assert get_settings(db_session) is current
    clear_settings_cache(db_session)
    assert get_settings(db_session).general.timezone == "UTC"


def test_engine_projection_maps_all_fields() -> None:
    payload = section_defaults()
    payload["general"]["timezone"] = "America/New_York"
    payload["precedence"]["order"] = [
        "prayers",
        "meetings",
        "office_hours",
        "pinned",
        "habits",
        "tasks",
        "backlog",
    ]
    payload["working_hours"]["days"]["1"] = {
        "office": {"start": "11:00", "end": "17:00"},
        "earliest_block": "06:00",
        "latest_block_end": "22:00",
    }
    payload["block_rules"].update(
        {
            "min_chunk_min": 20,
            "max_chunk_min": 200,
            "slot_granularity_min": 10,
            "planning_window_days": 21,
            "buffers_by_effort": {"high": 20, "medium": 11, "low": 2},
            "auto_apply_safe": False,
            "auto_apply_creates": "never",
            "safe_create_lead_min": 77,
            "ask_before_cross_day_moves": False,
            "placement_order": "deadline_first",
        }
    )
    payload["prayers"].update(
        {
            "qada_cap_per_day": 7,
            "qada_gap_min": 4,
            "meeting_gap_min": 8,
            "jummah_overrides_dhuhr": False,
        }
    )
    payload["prayers"]["prayers"][0].update({"enabled": False, "duration_min": 31, "edge_min": 6})
    settings = AppSettings(
        **{name: model.model_validate(payload[name]) for name, model in SECTION_MODELS.items()},
        vocabulary=[
            VocabularyEntry(
                id=UUID("11111111-1111-4111-8111-111111111111"),
                kind="effort",
                key="high",
                label="High",
                sort=1,
                enabled=False,
                meta={"office_hours_allowed": False},
            ),
            VocabularyEntry(
                id=UUID("22222222-2222-4222-8222-222222222222"),
                kind="effort",
                key="medium",
                label="Medium",
                sort=2,
                enabled=True,
                meta={"office_hours_allowed": True},
            ),
        ],
    )

    projected = engine_settings(settings)

    assert projected == EngineSettings(
        tz=ZoneInfo("America/New_York"),
        precedence=("prayers", "meetings", "office_hours", "pinned", "habits", "tasks", "backlog"),
        planning_window_days=21,
        slot_granularity_min=10,
        min_chunk_min=20,
        max_chunk_min=200,
        buffers_by_effort={"high": 20, "medium": 11, "low": 2},
        office_allowed_by_effort={"high": False, "medium": True},
        placement_order="deadline_first",
        day_rules={
            1: DayFrameRule(
                weekday=1,
                office=(time(11, 0), time(17, 0)),
                earliest_block=time(6, 0),
                latest_block_end=time(22, 0),
            ),
            **{
                weekday: DayFrameRule(
                    weekday=weekday,
                    office=(time(10, 0), time(18, 30)) if weekday <= 5 else None,
                    earliest_block=time(5, 0),
                    latest_block_end=time(23, 0),
                )
                for weekday in range(2, 8)
            },
        },
        prayer_rules={
            prayer.name: PrayerRule(
                name=prayer.name,
                enabled=prayer.enabled,
                duration_min=prayer.duration_min,
                edge_min=prayer.edge_min,
            )
            for prayer in settings.prayers.prayers
        },
        qada_cap_per_day=7,
        qada_gap_min=4,
        meeting_gap_min=8,
        jummah_overrides_dhuhr=False,
        auto_apply_safe=False,
        auto_apply_creates="never",
        safe_create_lead_min=77,
        ask_before_cross_day_moves=False,
    )


def test_engine_projection_rejects_unknown_timezone() -> None:
    payload = section_defaults()
    payload["general"]["timezone"] = "Unknown/Timezone"
    settings = AppSettings(
        **{name: model.model_validate(payload[name]) for name, model in SECTION_MODELS.items()},
        vocabulary=[],
    )

    with pytest.raises(SettingsValidationError, match="general.*timezone"):
        engine_settings(settings)
