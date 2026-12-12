"""The settings contract: one model per section, defaults from `seed/defaults.py` (DB-02).

These tests are the reason a default lives in exactly one place. They fail if a model
field drifts from §3's table, if a validator that protects the engine is lost, or if a
section stops round-tripping through the JSONB column.
"""

from __future__ import annotations

from datetime import time

import pytest
from pydantic import ValidationError

from scheduler.seed import defaults as D
from scheduler.services.settings_models import (
    SECTION_MODELS,
    BlockRulesSettings,
    GeneralSettings,
    GoogleSettings,
    NotificationSettings,
    PrayerConfig,
    PrayerSettings,
    PrecedenceSettings,
    WorkingHoursSettings,
    section_defaults,
)

EXPECTED_SECTIONS = {
    "general",
    "precedence",
    "working_hours",
    "block_rules",
    "prayers",
    "calendars",
    "habit_defaults",
    "task_defaults",
    "notifications",
    "backup",
    "agent",
    "llm",
    "google",
    "monitoring",
}


def test_every_section_is_registered_once() -> None:
    assert set(SECTION_MODELS) == EXPECTED_SECTIONS
    assert set(section_defaults()) == EXPECTED_SECTIONS


@pytest.mark.parametrize("section", sorted(EXPECTED_SECTIONS))
def test_section_round_trips_through_json(section: str) -> None:
    """`jsonb` stores the JSON form; reading it back must reproduce the model."""
    model = SECTION_MODELS[section]
    payload = model().model_dump(mode="json")
    assert model.model_validate(payload) == model()


def test_general_defaults() -> None:
    general = GeneralSettings()
    assert general.timezone == "Asia/Kolkata"
    assert general.week_starts_on == 1
    assert general.theme == "system"
    assert general.onboarded_steps == {}


def test_unknown_keys_are_rejected() -> None:
    with pytest.raises(ValidationError):
        GeneralSettings.model_validate({**GeneralSettings().model_dump(), "colour": "red"})


def test_google_client_id_cannot_be_stored_in_plaintext_settings() -> None:
    assert GoogleSettings().client_id is None
    with pytest.raises(ValidationError):
        GoogleSettings.model_validate({"client_id": "plaintext-client-id"})


def test_precedence_default_order() -> None:
    assert PrecedenceSettings().order == list(D.PRECEDENCE_ORDER)
    assert PrecedenceSettings().order[-1] == "backlog"


def test_precedence_accepts_any_permutation_with_backlog_last() -> None:
    order = ["tasks", "habits", "pinned", "office_hours", "prayers", "meetings", "backlog"]
    assert PrecedenceSettings(order=order).order == order


def test_precedence_rejects_a_dropped_item() -> None:
    incomplete = [item for item in D.PRECEDENCE_ORDER if item != "habits"]
    with pytest.raises(ValidationError):
        PrecedenceSettings(order=incomplete)


def test_precedence_rejects_backlog_in_the_middle() -> None:
    order = ["backlog", *[item for item in D.PRECEDENCE_ORDER if item != "backlog"]]
    with pytest.raises(ValidationError):
        PrecedenceSettings(order=order)


def test_working_hours_defaults() -> None:
    days = WorkingHoursSettings().days
    assert sorted(days) == [1, 2, 3, 4, 5, 6, 7]
    for weekday in (1, 2, 3, 4, 5):
        office = days[weekday].office
        assert office is not None
        assert (office.start, office.end) == (time(10, 0), time(18, 30))
    assert days[6].office is None
    assert days[7].office is None
    assert {day.earliest_block for day in days.values()} == {time(5, 0)}
    assert {day.latest_block_end for day in days.values()} == {time(23, 0)}


def test_working_hours_rejects_a_partial_week() -> None:
    days = D.working_days_default()
    days.pop(7)
    with pytest.raises(ValidationError):
        WorkingHoursSettings(days=days)


def test_working_hours_rejects_inverted_bounds() -> None:
    days = D.working_days_default()
    days[1]["earliest_block"] = time(23, 30)
    with pytest.raises(ValidationError):
        WorkingHoursSettings(days=days)


def test_block_rules_defaults() -> None:
    rules = BlockRulesSettings()
    assert (rules.min_chunk_min, rules.max_chunk_min) == (30, 180)
    assert rules.slot_granularity_min == 5
    assert rules.planning_window_days == 14
    assert rules.buffers_by_effort == {"high": 15, "medium": 10, "low": 0}
    assert rules.shrink_mode == "minimal"
    assert rules.placement_order == "earliest_first"
    assert rules.streak_break_threshold == 3


def test_min_chunk_cannot_exceed_max_chunk() -> None:
    with pytest.raises(ValidationError):
        BlockRulesSettings(min_chunk_min=120, max_chunk_min=60)


@pytest.mark.parametrize("granularity", [3, 7, 12])
def test_slot_granularity_must_be_a_multiple_of_five(granularity: int) -> None:
    with pytest.raises(ValidationError):
        BlockRulesSettings(slot_granularity_min=granularity)


def test_prayer_defaults_match_the_spec_table() -> None:
    settings = PrayerSettings()
    by_name = {prayer.name: prayer for prayer in settings.prayers}
    assert list(by_name) == ["fajr", "dhuhr", "jummah", "asr", "maghrib", "isha"]

    fajr = by_name["fajr"]
    assert (fajr.mode, fajr.fixed_time) == ("fixed", time(5, 15))
    assert fajr.duration_min == 30
    assert (fajr.window_start_offset_min, fajr.window_end_offset_min) == (-10, 50)
    assert fajr.edge_min == 10

    maghrib = by_name["maghrib"]
    assert maghrib.mode == "computed"
    assert maghrib.fixed_time is None
    assert maghrib.duration_min == 20
    assert (maghrib.window_start_offset_min, maghrib.window_end_offset_min) == (0, 40)

    assert settings.method_id == 1
    assert settings.madhab == "hanafi"
    assert settings.qada_cap_per_day == 5
    assert settings.meeting_gap_min == 5
    assert settings.drift_threshold_min == 10
    assert settings.location_name is None


def test_fixed_prayer_requires_a_fixed_time() -> None:
    with pytest.raises(ValidationError):
        PrayerConfig(
            name="fajr",
            mode="fixed",
            duration_min=30,
            window_start_offset_min=-10,
            window_end_offset_min=50,
        )


def test_computed_prayer_must_not_carry_a_fixed_time() -> None:
    with pytest.raises(ValidationError):
        PrayerConfig(
            name="maghrib",
            mode="computed",
            fixed_time=time(18, 20),
            duration_min=20,
            window_start_offset_min=0,
            window_end_offset_min=40,
        )


def test_duplicate_prayer_names_are_rejected() -> None:
    prayers = D.prayers_default()
    prayers[1] = dict(prayers[0])
    with pytest.raises(ValidationError):
        PrayerSettings(prayers=prayers)


def test_dropping_a_prayer_is_rejected() -> None:
    """Disable it instead: the engine expects the six anchors in a known order."""
    prayers = [prayer for prayer in D.prayers_default() if prayer["name"] != "jummah"]
    with pytest.raises(ValidationError):
        PrayerSettings(prayers=prayers)


def test_notification_defaults() -> None:
    notifications = NotificationSettings()
    assert notifications.block_start.enabled is True
    assert notifications.block_start.lead_min == 5
    assert notifications.overload_reminder_time == time(8, 0)
    assert notifications.channels == ["push"]
    assert notifications.quiet_hours is not None
    # Quiet hours cross midnight: 23:00 → 05:00.
    assert notifications.quiet_hours.start == time(23, 0)
    assert notifications.quiet_hours.end == time(5, 0)
