"""Pydantic models for every ``app_setting`` section (02-data-model §3).

One model per section, keyed in :data:`SECTION_MODELS`. The seeder writes
``model().model_dump(mode="json")`` into the row, and the read side (BE-05) validates
what comes back out, so this module is the contract between the table and the code.

Defaults are **constants from** :mod:`scheduler.seed.defaults` — no number, time or
threshold may be written inline here (SET-0). After the first seed the row is the
source of truth; these defaults only fill a missing section.

Every model forbids unknown keys: a stray field in stored JSON is a typo or a
dropped migration, and silently ignoring it hides a setting that the user thinks
they changed (D-44).
"""

from __future__ import annotations

from datetime import time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from scheduler.seed import defaults as D


class SettingsSection(BaseModel):
    """Base for every section and nested type: no unknown keys (D-44)."""

    model_config = ConfigDict(extra="forbid")


class TimeRange(SettingsSection):
    """``start``–``end``; ``end < start`` means the range crosses midnight."""

    start: time
    end: time


class GeneralSettings(SettingsSection):
    """Section ``general`` — FR-6 plus the app's own presentation bits."""

    timezone: str = D.DEFAULT_TIMEZONE
    week_starts_on: int = Field(default=D.WEEK_STARTS_ON, ge=1, le=7)
    #: WEB-27 / BE-25: google, location, office_hours, calendars_habits.
    onboarded_steps: dict[str, bool] = Field(default_factory=dict)
    theme: Literal["system", "dark", "light"] = D.DEFAULT_THEME


class PrecedenceSettings(SettingsSection):
    """Section ``precedence`` — SET-5: a permutation, ``backlog`` last."""

    order: list[D.PrecedenceItem] = Field(default_factory=lambda: list(D.PRECEDENCE_ORDER))

    @field_validator("order")
    @classmethod
    def _must_be_a_permutation(cls, value: list[str]) -> list[str]:
        if sorted(value) != sorted(D.PRECEDENCE_ORDER):
            raise ValueError(
                f"order must list each of {', '.join(D.PRECEDENCE_ORDER)} exactly once"
            )
        if value[-1] != D.BACKLOG:
            raise ValueError(f"'{D.BACKLOG}' must be last: it never schedules")
        return value


class DayHours(SettingsSection):
    """One weekday's office window and the outer bounds of the block grid."""

    office: TimeRange | None = None  # None = no office that day
    earliest_block: time
    latest_block_end: time

    @model_validator(mode="after")
    def _bounds_are_ordered(self) -> DayHours:
        if self.earliest_block >= self.latest_block_end:
            raise ValueError("earliest_block must be before latest_block_end")
        return self


class WorkingHoursSettings(SettingsSection):
    """Section ``working_hours`` — SET-7, OFF-1; keys are ISO weekdays 1..7."""

    days: dict[int, DayHours] = Field(
        default_factory=lambda: {
            day: DayHours(**hours) for day, hours in D.working_days_default().items()
        }
    )

    @field_validator("days")
    @classmethod
    def _must_cover_the_week(cls, value: dict[int, DayHours]) -> dict[int, DayHours]:
        if set(value) != set(D.WEEKDAYS):
            raise ValueError("days must have an entry for each of weekdays 1..7")
        return value


class BlockRulesSettings(SettingsSection):
    """Section ``block_rules`` — SET-8: chunk sizes, buffers, apply policy."""

    min_chunk_min: int = Field(default=D.MIN_CHUNK_MIN, ge=1)  # D-05
    max_chunk_min: int = Field(default=D.MAX_CHUNK_MIN, ge=1)
    slot_granularity_min: int = Field(  # D-26: 5-minute grid
        default=D.SLOT_GRANULARITY_MIN,
        ge=D.SLOT_GRANULARITY_MIN,
        multiple_of=D.SLOT_GRANULARITY_MIN,
    )
    planning_window_days: int = Field(default=D.PLANNING_WINDOW_DAYS, ge=1)  # FR-5
    #: FR-4 buffers, keyed by effort vocab key.
    buffers_by_effort: dict[str, int] = Field(default_factory=lambda: dict(D.BUFFERS_BY_EFFORT))
    auto_apply_safe: bool = D.AUTO_APPLY_SAFE  # RPL-4, D-14
    auto_apply_creates: Literal["when_safe", "never"] = D.AUTO_APPLY_CREATES  # D-14
    safe_create_lead_min: int = Field(default=D.SAFE_CREATE_LEAD_MIN, ge=0)  # D-14 rule 4
    ask_before_cross_day_moves: bool = D.ASK_BEFORE_CROSS_DAY_MOVES
    streak_break_threshold: int = Field(default=D.STREAK_BREAK_THRESHOLD, ge=1)  # HAB-7
    shrink_mode: Literal["minimal"] = D.SHRINK_MODE  # only mode; kept for display
    placement_order: Literal["earliest_first", "deadline_first"] = D.PLACEMENT_ORDER  # D-09
    replan_debounce_sec: int = Field(default=D.REPLAN_DEBOUNCE_SEC, ge=0)  # D-29

    @model_validator(mode="after")
    def _chunk_bounds(self) -> BlockRulesSettings:
        if self.min_chunk_min > self.max_chunk_min:
            raise ValueError("min_chunk_min must not exceed max_chunk_min")
        if any(buffer < 0 for buffer in self.buffers_by_effort.values()):
            raise ValueError("buffers_by_effort values must be zero or positive")
        return self


class PrayerConfig(SettingsSection):
    """One prayer's anchor, window and notification lead (PRY-1, PRY-2)."""

    name: D.PrayerName
    enabled: bool = True
    mode: Literal["fixed", "computed"]
    fixed_time: time | None = None  # required when mode=fixed
    computed_offset_min: int = 0  # added to the AlAdhan time when mode=computed
    duration_min: int = Field(ge=1)
    window_start_offset_min: int  # relative to the anchor; may be negative
    window_end_offset_min: int
    edge_min: int = Field(default=D.PRAYER_WINDOW_EDGE_MIN, ge=0)  # PRY-2
    notify_lead_min: int = Field(default=D.PRAYER_NOTIFY_LEAD_MIN, ge=0)  # SET-11

    @model_validator(mode="after")
    def _anchor_matches_mode(self) -> PrayerConfig:
        """A fixed prayer needs its time; a computed one must not carry a stale one."""
        if self.mode == "fixed" and self.fixed_time is None:
            raise ValueError(f"{self.name}: mode=fixed requires fixed_time")
        if self.mode == "computed" and self.fixed_time is not None:
            raise ValueError(f"{self.name}: mode=computed must not set fixed_time")
        return self


class PrayerSettings(SettingsSection):
    """Section ``prayers`` — SET-6: location, method, qada and the six prayers."""

    #: Set during onboarding (WEB-27 step 2); never shipped as a default.
    location_name: str | None = D.PRAYER_LOCATION_NAME
    latitude: float | None = D.PRAYER_LATITUDE
    longitude: float | None = D.PRAYER_LONGITUDE
    method_id: int = D.PRAYER_METHOD_ID  # AlAdhan method id (D-35)
    madhab: Literal["shafi", "hanafi"] = D.PRAYER_MADHAB  # sent as AlAdhan `school`
    jummah_overrides_dhuhr: bool = D.JUMMAH_OVERRIDES_DHUHR
    qada_rule: Literal["after_isha"] = D.QADA_RULE  # PRY-4 (only option)
    qada_cap_per_day: int = Field(default=D.QADA_CAP_PER_DAY, ge=0)
    qada_gap_min: int = Field(default=D.QADA_GAP_MIN, ge=0)
    meeting_gap_min: int = Field(default=D.MEETING_GAP_MIN, ge=0)  # D-07
    drift_threshold_min: int = Field(default=D.DRIFT_THRESHOLD_MIN, ge=0)  # PRY-8
    prayers: list[PrayerConfig] = Field(
        default_factory=lambda: [PrayerConfig(**prayer) for prayer in D.prayers_default()]
    )

    @model_validator(mode="after")
    def _six_prayers_once(self) -> PrayerSettings:
        """The engine relies on a predictable set: disable a prayer, never drop it."""
        names = [prayer.name for prayer in self.prayers]
        if len(names) != len(set(names)):
            raise ValueError("prayers must not repeat a name")
        missing = set(D.PRAYER_NAMES) - set(names)
        if missing:
            raise ValueError(f"prayers is missing: {', '.join(sorted(missing))}")
        return self


class CalendarRoutingSettings(SettingsSection):
    """Section ``calendars`` — SET-2..4: which calendar each kind of block uses."""

    prayers_calendar_id: UUID | None = None
    qada_calendar_id: UUID | None = None  # None = same as prayers
    habits_calendar_id: UUID | None = None
    #: Never used to guess (SET-3); only offered as a quick-pick in the UI.
    fallback_task_calendar_id: UUID | None = None
    all_day_events_busy: bool = D.ALL_DAY_EVENTS_BUSY
    #: Calendar names, mapped to ids once by discovery (IN-03).
    seed_names: dict[str, str] = Field(default_factory=D.calendar_seed_names_default)


class HabitDefaults(SettingsSection):
    """Section ``habit_defaults`` — SET-9."""

    min_min: int = Field(default=D.HABIT_MIN_MIN, ge=1)
    compressible: bool = D.HABIT_COMPRESSIBLE
    not_before: time = D.HABIT_NOT_BEFORE
    not_after: time = D.HABIT_NOT_AFTER
    priority_key: str = D.HABIT_PRIORITY_KEY


class InferenceRules(SettingsSection):
    """Capture-parser inference (BE-22, WEB-14); subject keywords live in vocab meta."""

    priority_words: dict[str, list[str]] = Field(default_factory=D.inference_priority_words_default)
    deadline_phrases: list[str] = Field(default_factory=D.inference_deadline_phrases_default)
    deadline_time: time = D.INFERENCE_DEADLINE_TIME
    estimate_from_last_similar: bool = D.INFERENCE_ESTIMATE_FROM_LAST


class TaskDefaults(SettingsSection):
    """Section ``task_defaults`` — SET-10."""

    subject_key: str | None = D.TASK_SUBJECT_KEY
    priority_key: str | None = D.TASK_PRIORITY_KEY  # None = must be chosen
    effort_key: str = D.TASK_EFFORT_KEY
    split_key: str = D.TASK_SPLIT_KEY
    inference: InferenceRules = Field(default_factory=InferenceRules)


class NotificationType(SettingsSection):
    """One notification kind: on/off and how long before the moment it fires."""

    enabled: bool = True
    lead_min: int = Field(default=0, ge=0)


class NotificationSettings(SettingsSection):
    """Section ``notifications`` — SET-11, UX-8, OVL-3."""

    block_start: NotificationType = Field(
        default_factory=lambda: NotificationType(lead_min=D.BLOCK_START_LEAD_MIN)
    )
    prayer: NotificationType = Field(
        default_factory=lambda: NotificationType(lead_min=D.PRAYER_NOTIFICATION_LEAD_MIN)
    )
    plan_approval: NotificationType = Field(default_factory=NotificationType)
    overload: NotificationType = Field(default_factory=NotificationType)
    overload_reminder_time: time = D.OVERLOAD_REMINDER_TIME  # OVL-3 "next morning"
    #: Prayer pushes ignore quiet hours (SET-11).
    quiet_hours: TimeRange | None = Field(
        default_factory=lambda: TimeRange(start=D.QUIET_HOURS_START, end=D.QUIET_HOURS_END)
    )
    channels: list[D.NOTIFICATION_CHANNEL] = Field(default_factory=D.notification_channels_default)


class BackupSettings(SettingsSection):
    """Section ``backup`` — SET-12, NFR-5."""

    notion_enabled: bool = D.NOTION_ENABLED
    notion_parent_page_id: str | None = D.NOTION_PARENT_PAGE_ID
    mirror_frequency: Literal["after_apply", "hourly", "daily"] = D.MIRROR_FREQUENCY
    retention_days: int = Field(default=D.BACKUP_RETENTION_DAYS, ge=1)
    pg_dump_to_drive: bool = D.PG_DUMP_TO_DRIVE
    #: Written by IN-08: tasks_db, habits_db, history_db, settings_page.
    notion_ids: dict[str, str] = Field(default_factory=dict)


class AgentSettings(SettingsSection):
    """Section ``agent`` — agent token defaults (AGT-*)."""

    default_rate_limit_per_hour: int = Field(default=D.AGENT_RATE_LIMIT_PER_HOUR, ge=1)
    default_daily_cap: int = Field(default=D.AGENT_DAILY_CAP, ge=1)
    default_batch_max: int = Field(default=D.AGENT_BATCH_MAX, ge=1)


class LlmSettings(SettingsSection):
    """Section ``llm`` — CAP-7. The API key is a ``secret`` row, never in here."""

    enabled: bool = D.LLM_ENABLED
    base_url: str = D.LLM_BASE_URL
    model: str = D.LLM_MODEL
    timeout_sec: int = Field(default=D.LLM_TIMEOUT_SEC, ge=1)


class GoogleSettings(SettingsSection):
    """Section ``google`` — SET-1. Credentials live encrypted in the ``secret`` table."""

    # Legacy null-only field: D-18 keeps the client id encrypted in the secret store.
    client_id: None = None
    #: None = APP_BASE_URL + /api/v1/google/callback (resolved by the caller, not here).
    redirect_uri: str | None = D.GOOGLE_REDIRECT_URI
    sync_interval_min: int = Field(default=D.GOOGLE_SYNC_INTERVAL_MIN, ge=1)  # D-29


class MonitoringSettings(SettingsSection):
    """Section ``monitoring`` — NFR-3/4.

    The Healthchecks ping URL and the Discord webhook are ``secret`` rows edited in
    Settings → Monitoring (WEB-24), not stored here.
    """

    hourly_plan_grace_min: int = Field(default=D.HOURLY_PLAN_GRACE_MIN, ge=0)
    loud_after_consecutive_misses: int = Field(default=D.LOUD_AFTER_CONSECUTIVE_MISSES, ge=1)


#: Section name → model. The seeder writes one row per entry; BE-05 reads them back.
SECTION_MODELS: dict[str, type[SettingsSection]] = {
    "general": GeneralSettings,
    "precedence": PrecedenceSettings,
    "working_hours": WorkingHoursSettings,
    "block_rules": BlockRulesSettings,
    "prayers": PrayerSettings,
    "calendars": CalendarRoutingSettings,
    "habit_defaults": HabitDefaults,
    "task_defaults": TaskDefaults,
    "notifications": NotificationSettings,
    "backup": BackupSettings,
    "agent": AgentSettings,
    "llm": LlmSettings,
    "google": GoogleSettings,
    "monitoring": MonitoringSettings,
}


def section_defaults() -> dict[str, dict[str, object]]:
    """Every section's default payload, ready for the ``app_setting.data`` column."""
    return {name: model().model_dump(mode="json") for name, model in SECTION_MODELS.items()}
