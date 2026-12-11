"""Pure, deterministic scheduling engine (02-engine-spec).

Rules for everything in this package (enforced by ``tests/test_architecture.py``):
stdlib imports only, no I/O, no ``datetime.now()``, no randomness.

The public surface is the types, the rule vocabulary and the invariant error. The
two entry points arrive with their packages — ``plan`` in EN-11 and ``diff`` in
EN-13 — and are re-exported here then, so callers only ever import
``scheduler.engine``.
"""

from __future__ import annotations

from scheduler.engine.diff import diff
from scheduler.engine.invariants import EngineInvariantError
from scheduler.engine.planner import plan
from scheduler.engine.rules import (
    RULES,
    Category,
    Rule,
    RuleCode,
    category_of,
    format_title,
    is_logged,
    rule,
    title_template,
)
from scheduler.engine.types import (
    Change,
    CurrentBlock,
    DayFrameRule,
    DayOverride,
    EngineSettings,
    FixedBlock,
    Flag,
    HabitIn,
    HabitResult,
    Interval,
    LogEntry,
    Meeting,
    OccurrenceIn,
    PlanInput,
    PlannedBlock,
    PlanOutput,
    PrayerDay,
    PrayerResult,
    PrayerRule,
    TaskIn,
    TaskResult,
)
from scheduler.engine.whatif import TaskGain, WhatIfResult, what_if

__all__ = [
    "RULES",
    "Category",
    "Change",
    "CurrentBlock",
    "DayFrameRule",
    "DayOverride",
    "EngineInvariantError",
    "EngineSettings",
    "FixedBlock",
    "Flag",
    "HabitIn",
    "HabitResult",
    "Interval",
    "LogEntry",
    "Meeting",
    "OccurrenceIn",
    "PlanInput",
    "PlanOutput",
    "PlannedBlock",
    "PrayerDay",
    "PrayerResult",
    "PrayerRule",
    "Rule",
    "RuleCode",
    "TaskIn",
    "TaskResult",
    "TaskGain",
    "WhatIfResult",
    "category_of",
    "diff",
    "format_title",
    "is_logged",
    "plan",
    "rule",
    "title_template",
    "what_if",
]
