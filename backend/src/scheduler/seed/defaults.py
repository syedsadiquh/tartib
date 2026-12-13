"""Default setting values (SET-0) — the one home of every scheduling number.

``services/settings_models.py`` imports these constants as its field defaults and
``seed/seeder.py`` writes the resulting payloads into ``app_setting`` on first run.
After that the database is the source of truth: a default is consulted only when a
section row is missing, and an edit is never overwritten (02-data-model §3, §4).

This module imports nothing from the application, so the models and the seeder can
both depend on it without a cycle. Numbers here are the plan's numbers verbatim —
changing one changes what a fresh install schedules, so it is a settings change,
not a code change, once the app has run.
"""

from __future__ import annotations

from datetime import time
from typing import Any, Literal

# --- owner (D-42) ---------------------------------------------------------------
OWNER_DISPLAY_NAME = "Me"
#: Used when ``OWNER_EMAIL`` is blank in a dev/test environment (D-44).
DEV_OWNER_EMAIL = "owner@tartib.local"

# --- general (FR-6) -------------------------------------------------------------
DEFAULT_TIMEZONE = "Asia/Kolkata"
WEEK_STARTS_ON = 1
DEFAULT_THEME = "system"

# --- precedence (SET-5) ---------------------------------------------------------
#: 'backlog' never schedules, so it is pinned last by the model's validator.
BACKLOG = "backlog"
PrecedenceItem = Literal[
    "meetings",
    "prayers",
    "office_hours",
    "pinned",
    "habits",
    "tasks",
    "backlog",
]
PRECEDENCE_ORDER: tuple[PrecedenceItem, ...] = (
    "meetings",
    "prayers",
    "office_hours",
    "pinned",
    "habits",
    "tasks",
    "backlog",
)

# --- working hours (SET-7, OFF-1) ----------------------------------------------
OFFICE_START = time(10, 0)
OFFICE_END = time(18, 30)
OFFICE_WEEKDAYS: tuple[int, ...] = (1, 2, 3, 4, 5)
WEEKDAYS: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7)
WORKING_DAY_EARLIEST = time(5, 0)
WORKING_DAY_LATEST_END = time(23, 0)


def working_days_default() -> dict[int, dict[str, Any]]:
    """Mon–Fri office 10:00–18:30; every day may hold blocks 05:00–23:00."""
    return {
        day: {
            "office": (
                {"start": OFFICE_START, "end": OFFICE_END} if day in OFFICE_WEEKDAYS else None
            ),
            "earliest_block": WORKING_DAY_EARLIEST,
            "latest_block_end": WORKING_DAY_LATEST_END,
        }
        for day in WEEKDAYS
    }


# --- block rules (SET-8, D-05, D-09, D-14, D-26, D-29) --------------------------
MIN_CHUNK_MIN = 30
MAX_CHUNK_MIN = 180
SLOT_GRANULARITY_MIN = 5
PLANNING_WINDOW_DAYS = 14
BUFFERS_BY_EFFORT: dict[str, int] = {"high": 15, "medium": 10, "low": 0}
AUTO_APPLY_SAFE = True
AUTO_APPLY_CREATES = "when_safe"
SAFE_CREATE_LEAD_MIN = 60
ASK_BEFORE_CROSS_DAY_MOVES = True
STREAK_BREAK_THRESHOLD = 3
SHRINK_MODE = "minimal"
PLACEMENT_ORDER = "earliest_first"
REPLAN_DEBOUNCE_SEC = 2

# --- prayers (SET-6, PRY-*) -----------------------------------------------------
#: Location is entered during onboarding (WEB-27) and is never shipped as a default.
PRAYER_LOCATION_NAME: str | None = None
PRAYER_LATITUDE: float | None = None
PRAYER_LONGITUDE: float | None = None
#: AlAdhan ``method`` id: 1 = University of Islamic Sciences, Karachi (D-35).
PRAYER_METHOD_ID = 1
#: AlAdhan ``school``: 1 = Hanafi.
PRAYER_MADHAB = "hanafi"
JUMMAH_OVERRIDES_DHUHR = True
QADA_RULE = "after_isha"
QADA_CAP_PER_DAY = 5
QADA_GAP_MIN = 0
MEETING_GAP_MIN = 5
DRIFT_THRESHOLD_MIN = 10
PRAYER_WINDOW_EDGE_MIN = 10
PRAYER_NOTIFY_LEAD_MIN = 0
# BE-13: keep an additional week of prayer instances for post-Isha qada placement.
PRAYER_SNAPSHOT_BUFFER_DAYS = 7
SUPPRESSED_CHANGE_TTL_HOURS = 24
#: BE-27: the live version treats the worker as stale after this long without a heartbeat.
WORKER_HEARTBEAT_STALE_SEC = 120
#: BE-27: window behind ``safe_applied_last_min`` on the live version payload.
SAFE_APPLIED_WINDOW_SEC = 60

#: IN-07: AlAdhan method names, recorded from ``GET /methods`` on 2026-12-12. Used only as the
#: offline fallback for the settings picker — id 6 is not published by the API.
PRAYER_METHODS: dict[int, str] = {
    0: "Shia Ithna-Ashari, Leva Institute, Qum",
    1: "University of Islamic Sciences, Karachi",
    2: "Islamic Society of North America (ISNA)",
    3: "Muslim World League",
    4: "Umm Al-Qura University, Makkah",
    5: "Egyptian General Authority of Survey",
    7: "Institute of Geophysics, University of Tehran",
    8: "Gulf Region",
    9: "Kuwait",
    10: "Qatar",
    11: "Majlis Ugama Islam Singapura, Singapore",
    12: "Union Organization Islamic de France",
    13: "Diyanet İşleri Başkanlığı, Turkey (experimental)",
    14: "Spiritual Administration of Muslims of Russia",
    15: "Moonsighting Committee Worldwide (Moonsighting.com)",
    16: "Dubai (experimental)",
    17: "Jabatan Kemajuan Islam Malaysia (JAKIM)",
    18: "Tunisia",
    19: "Algeria",
    20: "Kementerian Agama Republik Indonesia",
    21: "Morocco",
    22: "Comunidade Islamica de Lisboa",
    23: "Ministry of Awqaf, Islamic Affairs and Holy Places, Jordan",
}

#: IN-07 / PRY-8: Fajr and Isha depression angles per AlAdhan method id, as the method's own
#: definition states them. A method that defines Isha as an interval after Maghrib carries
#: ``None`` for the angle and the interval instead. An id missing here gets no cross-check and
#: the ``PRAYER_DRIFT_UNVERIFIED`` flag — never a guessed angle.
PRAYER_METHOD_ANGLES: dict[int, tuple[float, float | None, int | None]] = {
    1: (18.0, 18.0, None),  # Karachi
    2: (15.0, 15.0, None),  # ISNA
    3: (18.0, 17.0, None),  # Muslim World League
    4: (18.5, None, 90),  # Umm al-Qura: Isha is 90 minutes after Maghrib
    5: (19.5, 17.5, None),  # Egyptian General Authority
}

#: PRY-1. Windows are offsets from the anchor (negative = open before it); the
#: preferred time sits inside its window and the owner tunes both from Settings.
PRAYER_DEFAULTS: tuple[dict[str, Any], ...] = (
    {
        "name": "fajr",
        "mode": "fixed",
        "fixed_time": time(5, 15),
        "duration_min": 30,
        "window_start_offset_min": -10,
        "window_end_offset_min": 50,
    },
    {
        "name": "dhuhr",
        "mode": "fixed",
        "fixed_time": time(13, 0),
        "duration_min": 30,
        "window_start_offset_min": 0,
        "window_end_offset_min": 60,
    },
    {
        "name": "jummah",
        "mode": "fixed",
        "fixed_time": time(12, 45),
        "duration_min": 60,
        "window_start_offset_min": -15,
        "window_end_offset_min": 75,
    },
    {
        "name": "asr",
        "mode": "fixed",
        "fixed_time": time(15, 35),
        "duration_min": 25,
        "window_start_offset_min": -5,
        "window_end_offset_min": 70,
    },
    {
        "name": "maghrib",
        "mode": "computed",
        "duration_min": 20,
        "computed_offset_min": 0,
        "window_start_offset_min": 0,
        "window_end_offset_min": 40,
    },
    {
        "name": "isha",
        "mode": "fixed",
        "fixed_time": time(19, 45),
        "duration_min": 45,
        "window_start_offset_min": -15,
        "window_end_offset_min": 75,
    },
)

PrayerName = Literal["fajr", "dhuhr", "jummah", "asr", "maghrib", "isha"]
PRAYER_NAMES: tuple[PrayerName, ...] = ("fajr", "dhuhr", "jummah", "asr", "maghrib", "isha")


def prayers_default() -> list[dict[str, Any]]:
    """A fresh copy of PRY-1's six prayers (callers may mutate the result)."""
    return [dict(prayer) for prayer in PRAYER_DEFAULTS]


# --- calendars (SET-2..4) -------------------------------------------------------
#: Names resolve to ids once discovery runs; until then capture leaves NULL (SET-3).
CALENDAR_SEED_NAMES: dict[str, str] = {"prayers": "Prayers", "habits": "Tasks & Todos"}
ALL_DAY_EVENTS_BUSY = False


def calendar_seed_names_default() -> dict[str, str]:
    return dict(CALENDAR_SEED_NAMES)


# --- habit defaults (SET-9) -----------------------------------------------------
HABIT_MIN_MIN = 30
HABIT_COMPRESSIBLE = True
HABIT_NOT_BEFORE = time(6, 0)
HABIT_NOT_AFTER = time(22, 0)
HABIT_PRIORITY_KEY = "medium"
#: HAB-7: this many consecutive skipped occurrences end the habit and reset its streak.
HABIT_SKIP_BREAK_THRESHOLD = 3

# --- task defaults (SET-10) -----------------------------------------------------
#: ``None`` keeps the capture gate honest: the user must pick a subject/priority.
TASK_SUBJECT_KEY: str | None = None
TASK_PRIORITY_KEY: str | None = None
TASK_EFFORT_KEY = "medium"
TASK_SPLIT_KEY = "auto"

#: BE-22 / WEB-14 capture parser vocabulary.
INFERENCE_PRIORITY_WORDS: dict[str, list[str]] = {
    "high": ["high", "urgent", "p1", "!!"],
    "medium": ["med", "medium", "p2"],
    "low": ["low", "p3"],
}
INFERENCE_DEADLINE_PHRASES: list[str] = ["before", "by", "due"]
INFERENCE_DEADLINE_TIME = time(23, 59)
INFERENCE_ESTIMATE_FROM_LAST = True


def inference_priority_words_default() -> dict[str, list[str]]:
    return {key: list(words) for key, words in INFERENCE_PRIORITY_WORDS.items()}


def inference_deadline_phrases_default() -> list[str]:
    return list(INFERENCE_DEADLINE_PHRASES)


# --- notifications (SET-11, UX-8, OVL-3) ---------------------------------------
BLOCK_START_LEAD_MIN = 5
PRAYER_NOTIFICATION_LEAD_MIN = 0
OVERLOAD_REMINDER_TIME = time(8, 0)
#: Prayer pushes ignore quiet hours (SET-11).
QUIET_HOURS_START = time(23, 0)
QUIET_HOURS_END = time(5, 0)
NOTIFICATION_CHANNEL = Literal["push", "discord"]
NOTIFICATION_CHANNELS: tuple[NOTIFICATION_CHANNEL, ...] = ("push",)


def notification_channels_default() -> list[NOTIFICATION_CHANNEL]:
    return list(NOTIFICATION_CHANNELS)


# --- backup (SET-12, NFR-5) -----------------------------------------------------
NOTION_ENABLED = False
NOTION_PARENT_PAGE_ID: str | None = None
MIRROR_FREQUENCY = "after_apply"
BACKUP_RETENTION_DAYS = 14
PG_DUMP_TO_DRIVE = False

# --- agent (AGT-*) --------------------------------------------------------------
AGENT_RATE_LIMIT_PER_HOUR = 200
AGENT_DAILY_CAP = 500
AGENT_BATCH_MAX = 100

# --- llm (CAP-7) ----------------------------------------------------------------
LLM_ENABLED = False
LLM_BASE_URL = "https://api.deepseek.com"
LLM_MODEL = "deepseek-chat"
LLM_TIMEOUT_SEC = 20

# --- google (SET-1, D-29) -------------------------------------------------------
#: ``None`` = ``APP_BASE_URL`` + ``/api/v1/google/callback`` (computed by the service).
GOOGLE_REDIRECT_URI: str | None = None
GOOGLE_SYNC_INTERVAL_MIN = 5

# --- monitoring (NFR-3/4) -------------------------------------------------------
HOURLY_PLAN_GRACE_MIN = 5
LOUD_AFTER_CONSECUTIVE_MISSES = 3

# --- vocabulary seed (02-data-model §4, SET-17) --------------------------------
#: ``key`` is a stable machine key; ``label`` is what the user renames. Subject
#: ``meta.default_calendar`` holds a calendar *name* until discovery rewrites it.
VOCAB_SEED: tuple[dict[str, Any], ...] = (
    {
        "kind": "priority",
        "key": "high",
        "label": "High",
        "sort": 1,
        "meta": {"rank": 3, "color": "purple"},
    },
    {
        "kind": "priority",
        "key": "medium",
        "label": "Med",
        "sort": 2,
        "meta": {"rank": 2, "color": "blue"},
    },
    {
        "kind": "priority",
        "key": "low",
        "label": "Low",
        "sort": 3,
        "meta": {"rank": 1, "color": "gray"},
    },
    {
        "kind": "effort",
        "key": "high",
        "label": "High",
        "sort": 1,
        "meta": {"office_hours_allowed": False},
    },
    {
        "kind": "effort",
        "key": "medium",
        "label": "Medium",
        "sort": 2,
        "meta": {"office_hours_allowed": True},
    },
    {
        "kind": "effort",
        "key": "low",
        "label": "Low",
        "sort": 3,
        "meta": {"office_hours_allowed": True},
    },
    {
        "kind": "split_mode",
        "key": "atomic",
        "label": "Atomic",
        "sort": 1,
        "meta": {"behaviour": "atomic"},
    },
    {
        "kind": "split_mode",
        "key": "subtasks",
        "label": "Subtasks",
        "sort": 2,
        "meta": {"behaviour": "subtasks"},
    },
    {
        "kind": "split_mode",
        "key": "auto",
        "label": "Auto",
        "sort": 3,
        "meta": {"behaviour": "auto"},
    },
    {
        "kind": "subject",
        "key": "cybersec",
        "label": "cybersec",
        "sort": 1,
        "meta": {
            "default_calendar": "Learnings",
            "default_priority": "high",
            "default_effort": "high",
            "keywords": ["cyber", "cybersec", "recon", "enumeration", "portswigger", "burp"],
        },
    },
    {
        "kind": "subject",
        "key": "sys_design",
        "label": "sys design",
        "sort": 2,
        "meta": {
            "default_calendar": "Learnings",
            "default_priority": "high",
            "default_effort": "high",
            "keywords": ["system design", "sys design", "sharding", "caching", "rate limit"],
        },
    },
    {
        "kind": "subject",
        "key": "arabic",
        "label": "Arabic",
        "sort": 3,
        "meta": {
            "default_calendar": "Arabic",
            "default_priority": "medium",
            "keywords": ["arabic"],
        },
    },
    {
        "kind": "subject",
        "key": "personal",
        "label": "personal",
        "sort": 4,
        "meta": {
            "default_calendar": "Family",
            "default_priority": "low",
            "keywords": ["call", "family", "home"],
        },
    },
    {
        "kind": "subject",
        "key": "fun",
        "label": "fun",
        "sort": 5,
        "meta": {
            "default_calendar": "Fun/Entertainment/Trips",
            "default_priority": "medium",
            "keywords": ["trip", "movie", "goa"],
        },
    },
    {
        "kind": "subject",
        "key": "admin",
        "label": "admin",
        "sort": 6,
        "meta": {
            "default_calendar": None,
            "default_priority": "low",
            "keywords": ["renew", "fix", "template", "admin"],
        },
    },
)


def vocab_seed_rows() -> list[dict[str, Any]]:
    """A fresh copy of §4's rows (``meta`` copied one level deep)."""
    return [{**row, "meta": dict(row["meta"])} for row in VOCAB_SEED]
