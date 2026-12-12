"""Validated settings reads and their pure-engine projection."""

from __future__ import annotations

from typing import Any, Literal, cast
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.engine.types import DayFrameRule, EngineSettings, PrayerRule
from scheduler.models import OWNER_ID, AppSetting, VocabItem
from scheduler.services.settings_models import (
    SECTION_MODELS,
    AgentSettings,
    BackupSettings,
    BlockRulesSettings,
    CalendarRoutingSettings,
    GeneralSettings,
    GoogleSettings,
    HabitDefaults,
    LlmSettings,
    MonitoringSettings,
    NotificationSettings,
    PrayerSettings,
    PrecedenceSettings,
    SettingsSection,
    TaskDefaults,
    WorkingHoursSettings,
)

_SETTINGS_CACHE_KEY = "scheduler.app_settings"


class SettingsValidationError(ValueError):
    """Stored settings are missing, invalid, or inconsistent with their contract."""


class VocabularyEntry(BaseModel):
    """One stored user-editable field option."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    kind: Literal["subject", "priority", "effort", "split_mode"]
    key: str
    label: str
    sort: int
    enabled: bool
    meta: dict[str, Any]


class AppSettings(BaseModel):
    """Fully validated in-memory view of the app's stored setting sections."""

    model_config = ConfigDict(extra="forbid")

    general: GeneralSettings
    precedence: PrecedenceSettings
    working_hours: WorkingHoursSettings
    block_rules: BlockRulesSettings
    prayers: PrayerSettings
    calendars: CalendarRoutingSettings
    habit_defaults: HabitDefaults
    task_defaults: TaskDefaults
    notifications: NotificationSettings
    backup: BackupSettings
    agent: AgentSettings
    llm: LlmSettings
    google: GoogleSettings
    monitoring: MonitoringSettings
    vocabulary: list[VocabularyEntry]


def get_settings(session: Session) -> AppSettings:
    """Load and validate every setting and vocabulary row once per session/request."""
    cached = session.info.get(_SETTINGS_CACHE_KEY)
    if cached is not None:
        return cast(AppSettings, cached)

    rows = session.scalars(
        select(AppSetting).where(AppSetting.user_id == OWNER_ID).order_by(AppSetting.section)
    ).all()
    row_by_section = {row.section: row for row in rows}
    expected = set(SECTION_MODELS)
    actual = set(row_by_section)
    missing = sorted(expected - actual)
    unknown = sorted(actual - expected)
    if missing or unknown:
        sections = []
        if missing:
            sections.append(f"missing sections: {', '.join(missing)}")
        if unknown:
            sections.append(f"unknown sections: {', '.join(unknown)}")
        raise SettingsValidationError("Invalid app settings; " + "; ".join(sections))

    validated: dict[str, SettingsSection] = {}
    for section, model in SECTION_MODELS.items():
        try:
            validated[section] = model.model_validate(row_by_section[section].data)
        except ValidationError as exc:
            raise SettingsValidationError(f"Invalid settings section '{section}': {exc}") from exc

    vocab_rows = session.scalars(
        select(VocabItem)
        .where(VocabItem.user_id == OWNER_ID)
        .order_by(VocabItem.kind, VocabItem.sort, VocabItem.key)
    ).all()
    try:
        payload: dict[str, Any] = {
            **validated,
            "vocabulary": [
                VocabularyEntry.model_validate(
                    {
                        "id": row.id,
                        "kind": row.kind,
                        "key": row.key,
                        "label": row.label,
                        "sort": row.sort,
                        "enabled": row.enabled,
                        "meta": row.meta,
                    }
                )
                for row in vocab_rows
            ],
        }
        settings = AppSettings.model_validate(payload)
    except ValidationError as exc:
        raise SettingsValidationError(f"Invalid settings vocabulary: {exc}") from exc
    session.info[_SETTINGS_CACHE_KEY] = settings
    return settings


def clear_settings_cache(session: Session) -> None:
    """Invalidate the per-session memo after a settings write in the same request."""
    session.info.pop(_SETTINGS_CACHE_KEY, None)


def engine_settings(app: AppSettings) -> EngineSettings:
    """Project stored preferences into the immutable types consumed by the engine."""
    try:
        timezone = ZoneInfo(app.general.timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise SettingsValidationError(
            f"Invalid settings section 'general': unknown timezone '{app.general.timezone}'"
        ) from exc

    day_rules = {
        weekday: DayFrameRule(
            weekday=weekday,
            office=(hours.office.start, hours.office.end) if hours.office is not None else None,
            earliest_block=hours.earliest_block,
            latest_block_end=hours.latest_block_end,
        )
        for weekday, hours in sorted(app.working_hours.days.items())
    }
    prayer_rules: dict[str, PrayerRule] = {
        prayer.name: PrayerRule(
            name=prayer.name,
            enabled=prayer.enabled,
            duration_min=prayer.duration_min,
            edge_min=prayer.edge_min,
        )
        for prayer in app.prayers.prayers
    }
    office_allowed_by_effort = {
        entry.key: _office_hours_allowed(entry)
        for entry in app.vocabulary
        if entry.kind == "effort"
    }
    block_rules = app.block_rules
    prayer_settings = app.prayers
    return EngineSettings(
        tz=timezone,
        precedence=tuple(app.precedence.order),
        planning_window_days=block_rules.planning_window_days,
        slot_granularity_min=block_rules.slot_granularity_min,
        min_chunk_min=block_rules.min_chunk_min,
        max_chunk_min=block_rules.max_chunk_min,
        buffers_by_effort=dict(block_rules.buffers_by_effort),
        office_allowed_by_effort=office_allowed_by_effort,
        placement_order=block_rules.placement_order,
        day_rules=day_rules,
        prayer_rules=prayer_rules,
        qada_cap_per_day=prayer_settings.qada_cap_per_day,
        qada_gap_min=prayer_settings.qada_gap_min,
        meeting_gap_min=prayer_settings.meeting_gap_min,
        jummah_overrides_dhuhr=prayer_settings.jummah_overrides_dhuhr,
        auto_apply_safe=block_rules.auto_apply_safe,
        auto_apply_creates=block_rules.auto_apply_creates,
        safe_create_lead_min=block_rules.safe_create_lead_min,
        ask_before_cross_day_moves=block_rules.ask_before_cross_day_moves,
    )


def _office_hours_allowed(entry: VocabularyEntry) -> bool:
    """Missing metadata is conservative: this effort is held outside office hours."""
    value = entry.meta.get("office_hours_allowed", False)
    if not isinstance(value, bool):
        raise SettingsValidationError(
            f"Invalid effort vocabulary '{entry.key}': office_hours_allowed must be boolean"
        )
    return value
