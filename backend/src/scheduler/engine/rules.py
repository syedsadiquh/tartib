"""Rule codes and categories (03-engine §3) — the engine's whole vocabulary.

Every decision and every flag the engine emits carries **exactly one** rule code.
The category drives the engine log's filter chips (All · Shrinks · Held · Prayers ·
Released), so a code's category is part of the UI contract, not a comment.

``title`` is the UI title template (``str.format`` fields in braces). An empty
template means the UI does not log the code — those are the placement decisions
that describe the normal case (a meeting simply exists, a task chunk is simply
placed).

Nothing here may be invented: the set is closed. A new code is a plans change plus
a ``PROPOSED`` entry in ``docs/decisions.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Category(StrEnum):
    """Engine-log filter groups. ``pin``, ``sync`` and ``apply`` are used by the
    services (BE-15, IN-05, BE-14) and carry no engine code yet."""

    SHRINK = "shrink"
    HELD = "held"
    PRAYER = "prayer"
    RELEASE = "release"
    PLACEMENT = "placement"
    FLAG = "flag"
    PIN = "pin"
    SYNC = "sync"
    APPLY = "apply"
    SYSTEM = "system"


class RuleCode(StrEnum):
    """Every code of §3, verbatim."""

    # --- prayers ---
    PRAYER_PLACED = "PRAYER_PLACED"
    PRAYER_SHIFTED = "PRAYER_SHIFTED"
    PRAYER_QADA = "PRAYER_QADA"
    PRAYER_QADA_STACKED = "PRAYER_QADA_STACKED"
    PRAYER_QADA_CAP = "PRAYER_QADA_CAP"
    PRAYER_QADA_NO_ROOM = "PRAYER_QADA_NO_ROOM"
    PRAYER_LOCATION_MISSING = "PRAYER_LOCATION_MISSING"
    PRAYER_DRIFT = "PRAYER_DRIFT"
    PRAYER_PRAYED_RELEASED = "PRAYER_PRAYED_RELEASED"

    # --- meetings ---
    MEETING_FIXED = "MEETING_FIXED"
    MEETING_CONFLICT = "MEETING_CONFLICT"

    # --- pinned / frozen ---
    PINNED_LEFT_ALONE = "PINNED_LEFT_ALONE"
    PINNED_CONFLICT = "PINNED_CONFLICT"

    # --- habits ---
    HABIT_PLACED = "HABIT_PLACED"
    HABIT_MOVED = "HABIT_MOVED"
    HABIT_FIT_COMPRESSED = "HABIT_FIT_COMPRESSED"
    HABIT_NO_ROOM = "HABIT_NO_ROOM"
    HABIT_SKIPPED_RELEASED = "HABIT_SKIPPED_RELEASED"
    HABIT_SHRUNK_FOR_TASK = "HABIT_SHRUNK_FOR_TASK"
    HABIT_HELD_AT_FLOOR = "HABIT_HELD_AT_FLOOR"
    HABIT_HARD_NOT_COMPRESSED = "HABIT_HARD_NOT_COMPRESSED"

    # --- tasks ---
    TASK_PLACED = "TASK_PLACED"
    TASK_KEPT_SLOT = "TASK_KEPT_SLOT"
    TASK_PLACED_EARLIER_DAY = "TASK_PLACED_EARLIER_DAY"
    TASK_PARTIAL_FLAGGED = "TASK_PARTIAL_FLAGGED"
    TASK_NO_SLOT = "TASK_NO_SLOT"
    TASK_BLOCKED_MISSING_FIELDS = "TASK_BLOCKED_MISSING_FIELDS"
    TASK_BLOCKED_NO_CALENDAR = "TASK_BLOCKED_NO_CALENDAR"
    TASK_BLOCKED_DEPENDENCY = "TASK_BLOCKED_DEPENDENCY"
    TASK_BLOCKED_PINNED = "TASK_BLOCKED_PINNED"
    TASK_OVERFLOW = "TASK_OVERFLOW"
    TASK_DEFERRED = "TASK_DEFERRED"
    TASK_ATOMIC_NO_FIT = "TASK_ATOMIC_NO_FIT"

    # --- pre-clean and freed time ---
    PRECLEAN_SOURCE_CLOSED = "PRECLEAN_SOURCE_CLOSED"
    PRECLEAN_ORPHAN = "PRECLEAN_ORPHAN"
    CALENDAR_UNROUTED = "CALENDAR_UNROUTED"
    PRECLEAN_NO_LONGER_FITS = "PRECLEAN_NO_LONGER_FITS"
    FREED_REFILLED_FLAGGED_FIRST = "FREED_REFILLED_FLAGGED_FIRST"


@dataclass(frozen=True, slots=True)
class Rule:
    """One code's category and UI title template ("" = not logged in the UI)."""

    code: RuleCode
    category: Category
    title: str


#: §3's table, transcribed. Keep the order of the plan so a diff is readable.
RULES: Final[Mapping[RuleCode, Rule]] = {
    RuleCode.PRAYER_PLACED: Rule(RuleCode.PRAYER_PLACED, Category.PRAYER, "{prayer} at {time}"),
    RuleCode.PRAYER_SHIFTED: Rule(
        RuleCode.PRAYER_SHIFTED, Category.PRAYER, "{prayer} moved {from} → {to}"
    ),
    RuleCode.PRAYER_QADA: Rule(RuleCode.PRAYER_QADA, Category.PRAYER, "{prayer} → qada after Isha"),
    RuleCode.PRAYER_QADA_STACKED: Rule(
        RuleCode.PRAYER_QADA_STACKED, Category.PRAYER, "{prayer} stacked as qada #{n}"
    ),
    RuleCode.PRAYER_QADA_CAP: Rule(
        RuleCode.PRAYER_QADA_CAP, Category.FLAG, "Qada cap reached on {date}"
    ),
    RuleCode.PRAYER_QADA_NO_ROOM: Rule(
        RuleCode.PRAYER_QADA_NO_ROOM,
        Category.FLAG,
        "No room for qada {prayer} on {date} — pray and mark it",
    ),
    RuleCode.PRAYER_LOCATION_MISSING: Rule(
        RuleCode.PRAYER_LOCATION_MISSING,
        Category.FLAG,
        "Set your location to compute {prayer}",
    ),
    RuleCode.PRAYER_DRIFT: Rule(
        RuleCode.PRAYER_DRIFT, Category.FLAG, "{prayer} drift {n}m — check location/method"
    ),
    RuleCode.PRAYER_PRAYED_RELEASED: Rule(
        RuleCode.PRAYER_PRAYED_RELEASED,
        Category.RELEASE,
        "{prayer} prayed at {time} — {n}m freed",
    ),
    RuleCode.MEETING_FIXED: Rule(RuleCode.MEETING_FIXED, Category.PLACEMENT, ""),
    RuleCode.MEETING_CONFLICT: Rule(
        RuleCode.MEETING_CONFLICT, Category.FLAG, "Meeting overlaps {other}"
    ),
    RuleCode.PINNED_LEFT_ALONE: Rule(
        RuleCode.PINNED_LEFT_ALONE, Category.HELD, "Pinned, engine left alone"
    ),
    RuleCode.PINNED_CONFLICT: Rule(
        RuleCode.PINNED_CONFLICT, Category.FLAG, "{title} overlaps {other}"
    ),
    RuleCode.HABIT_PLACED: Rule(RuleCode.HABIT_PLACED, Category.PLACEMENT, ""),
    RuleCode.HABIT_MOVED: Rule(RuleCode.HABIT_MOVED, Category.PLACEMENT, "{habit} moved to {time}"),
    RuleCode.HABIT_FIT_COMPRESSED: Rule(
        RuleCode.HABIT_FIT_COMPRESSED,
        Category.SHRINK,
        "{habit} fit at {n}m (ideal {ideal}m)",
    ),
    RuleCode.HABIT_NO_ROOM: Rule(
        RuleCode.HABIT_NO_ROOM, Category.FLAG, "{habit} has no room on {date}"
    ),
    RuleCode.HABIT_SKIPPED_RELEASED: Rule(
        RuleCode.HABIT_SKIPPED_RELEASED,
        Category.RELEASE,
        "{habit} skipped — {time} released",
    ),
    RuleCode.HABIT_SHRUNK_FOR_TASK: Rule(
        RuleCode.HABIT_SHRUNK_FOR_TASK,
        Category.SHRINK,
        "{habit} gave up {n} minutes — not {more}",
    ),
    RuleCode.HABIT_HELD_AT_FLOOR: Rule(
        RuleCode.HABIT_HELD_AT_FLOOR, Category.HELD, "{habit} held at floor {min}m"
    ),
    RuleCode.HABIT_HARD_NOT_COMPRESSED: Rule(
        RuleCode.HABIT_HARD_NOT_COMPRESSED, Category.HELD, "{habit} is hard — not compressed"
    ),
    RuleCode.TASK_PLACED: Rule(RuleCode.TASK_PLACED, Category.PLACEMENT, "{task} → {day} {time}"),
    RuleCode.TASK_KEPT_SLOT: Rule(RuleCode.TASK_KEPT_SLOT, Category.PLACEMENT, ""),
    RuleCode.TASK_PLACED_EARLIER_DAY: Rule(
        RuleCode.TASK_PLACED_EARLIER_DAY, Category.PLACEMENT, ""
    ),
    RuleCode.TASK_PARTIAL_FLAGGED: Rule(
        RuleCode.TASK_PARTIAL_FLAGGED,
        Category.FLAG,
        "{task}: {placed} placed, {short} short",
    ),
    RuleCode.TASK_NO_SLOT: Rule(RuleCode.TASK_NO_SLOT, Category.FLAG, "{task} could not be placed"),
    RuleCode.TASK_BLOCKED_MISSING_FIELDS: Rule(
        RuleCode.TASK_BLOCKED_MISSING_FIELDS, Category.FLAG, "{task} needs {fields}"
    ),
    RuleCode.TASK_BLOCKED_NO_CALENDAR: Rule(
        RuleCode.TASK_BLOCKED_NO_CALENDAR, Category.FLAG, "{task} needs a calendar"
    ),
    RuleCode.TASK_BLOCKED_DEPENDENCY: Rule(
        RuleCode.TASK_BLOCKED_DEPENDENCY, Category.FLAG, "{task} waits for {dep}"
    ),
    RuleCode.TASK_BLOCKED_PINNED: Rule(
        RuleCode.TASK_BLOCKED_PINNED, Category.FLAG, "{task} blocked by pinned {title}"
    ),
    RuleCode.TASK_OVERFLOW: Rule(
        RuleCode.TASK_OVERFLOW, Category.FLAG, "{task}: {n}m placed after the deadline"
    ),
    RuleCode.TASK_DEFERRED: Rule(RuleCode.TASK_DEFERRED, Category.PLACEMENT, ""),
    RuleCode.TASK_ATOMIC_NO_FIT: Rule(
        RuleCode.TASK_ATOMIC_NO_FIT, Category.FLAG, "{task} needs {n}m in one piece"
    ),
    RuleCode.PRECLEAN_SOURCE_CLOSED: Rule(
        RuleCode.PRECLEAN_SOURCE_CLOSED,
        Category.RELEASE,
        "{title} removed — {reason}",
    ),
    RuleCode.PRECLEAN_ORPHAN: Rule(
        RuleCode.PRECLEAN_ORPHAN, Category.RELEASE, "Remove stray event {title}?"
    ),
    RuleCode.CALENDAR_UNROUTED: Rule(
        RuleCode.CALENDAR_UNROUTED,
        Category.FLAG,
        "{kind} has no calendar — choose one in Settings",
    ),
    RuleCode.PRECLEAN_NO_LONGER_FITS: Rule(
        RuleCode.PRECLEAN_NO_LONGER_FITS, Category.PLACEMENT, "{title} no longer fits"
    ),
    RuleCode.FREED_REFILLED_FLAGGED_FIRST: Rule(
        RuleCode.FREED_REFILLED_FLAGGED_FIRST,
        Category.RELEASE,
        "{task} took the freed {time}",
    ),
}


def rule(code: RuleCode) -> Rule:
    """The code's category and template. A missing entry is a bug, not a fallback."""
    return RULES[code]


def category_of(code: RuleCode) -> Category:
    return RULES[code].category


def title_template(code: RuleCode) -> str:
    """The UI title template; ``""`` means the UI does not log this code."""
    return RULES[code].title


def is_logged(code: RuleCode) -> bool:
    """True when the engine log shows this code (a template exists)."""
    return bool(RULES[code].title)


def format_title(code: RuleCode, **fields: object) -> str:
    """Fill the template; an un-logged code formats to ``""``."""
    template = RULES[code].title
    return template.format(**fields) if template else ""
