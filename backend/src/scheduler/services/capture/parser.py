"""The deterministic capture parser: one line in, one draft row out (BE-22, CAP-1..8).

It is pure — no session, no clock, no I/O — because the same text must always parse the same
way, and the review table's promise is that an unpicked line is exactly the line the parser
left alone. Everything it reads about the owner arrives through :class:`ParseContext`.

What it extracts: duration (`1h`, `90m`, `1h 45`, `1h45m`, `1.5h`), a priority word, a
deadline phrase (`before|by|due <day|date>`), the subject from its keywords, that subject's
default calendar and effort, and `after <title>` dependencies inside one paste. What it cannot
decide becomes an issue on the row (`missing_estimate`, `no_calendar`, `unknown_unit`) rather
than a guess.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, Calendar
from scheduler.schemas.capture import DraftRow
from scheduler.services.settings import AppSettings, get_settings

#: Duration fragments. The combo form is tried first so `1h45m` is one estimate, not two.
_COMBO = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\s*(\d+)\s*m(?:in|ins|inute|inutes)?\b", re.I
)
#: `1h 45` — an hour word followed by a bare count means minutes, as people write it.
_HOURS_AND_MINUTES = re.compile(r"\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\s+(\d{1,2})\b", re.I)
_HOURS = re.compile(r"\b(\d+(?:\.\d+)?)\s*h(?:r|rs|our|ours)?\b", re.I)
_MINUTES = re.compile(r"\b(\d+)\s*m(?:in|ins|inute|inutes)?\b", re.I)
#: A count followed by a word that is not a time unit — reported, never guessed.
_UNKNOWN_UNIT = re.compile(r"\b(\d+(?:\.\d+)?)\s*([a-z]+)\b", re.I)
#: Words that follow a number without ever meaning a duration.
_NOT_A_UNIT = {
    "a",
    "an",
    "and",
    "at",
    "day",
    "days",
    "for",
    "in",
    "next",
    "of",
    "on",
    "the",
    "to",
    "today",
    "tomorrow",
    "week",
    "weeks",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "mon",
    "tue",
    "tues",
    "wed",
    "thu",
    "thur",
    "thurs",
    "fri",
    "sat",
    "sun",
}

_DEADLINE = re.compile(
    r"\b(?:before|by|due)\s+(?P<when>"
    r"tomorrow|today|next week|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun|"
    r"\d{4}-\d{2}-\d{2}"
    r")\b",
    re.I,
)
_DEPENDENCY = re.compile(r"\b(?:after|depends on)\s+(?P<ref>[^,;|]+)", re.I)
_BULLET = re.compile(r"^[-*•]\s+")
_NUMBERED = re.compile(r"^\d+[.)]\s+")
_SEPARATORS = re.compile(r"\s*[:|,;]+\s*")
#: A run of dashes left behind by a cut fragment collapses to one em dash.
_DASH_RUN = re.compile(r"(?:\s*[—–-]+\s*)+")
_WEEKDAYS = {
    "monday": 1,
    "tuesday": 2,
    "wednesday": 3,
    "thursday": 4,
    "friday": 5,
    "saturday": 6,
    "sunday": 7,
    "mon": 1,
    "tue": 2,
    "tues": 2,
    "wed": 3,
    "thu": 4,
    "thur": 4,
    "thurs": 4,
    "fri": 5,
    "sat": 6,
    "sun": 7,
}


@dataclass(frozen=True, slots=True)
class ParseContext:
    """Everything the parser needs, resolved once per request (or per test)."""

    settings: AppSettings
    today: date
    tz: ZoneInfo
    #: Calendars by casefolded summary — the only names a subject may point at.
    calendars_by_name: Mapping[str, UUID]
    #: Calendars the owner actually has, so a stale subject default resolves to nothing.
    calendar_ids: frozenset[UUID]


def build_context(session: Session, today: date) -> ParseContext:
    """Read the settings and calendars once; the parser itself stays pure."""
    settings = get_settings(session)
    rows = session.scalars(
        select(Calendar).where(Calendar.user_id == OWNER_ID).order_by(Calendar.summary)
    ).all()
    return ParseContext(
        settings=settings,
        today=today,
        tz=ZoneInfo(settings.general.timezone),
        calendars_by_name={row.summary.strip().casefold(): row.id for row in rows},
        calendar_ids=frozenset(row.id for row in rows),
    )


def _minutes(hours: float | None, minutes: int | None) -> int | None:
    total = 0.0
    if hours is not None:
        total += hours * 60
    if minutes is not None:
        total += minutes
    return round(total) if total else None


def _take_duration(text: str) -> tuple[int | None, str, str | None]:
    """Return ``(est_min, remaining text, unknown-unit phrase or None)``."""
    combo = _COMBO.search(text)
    if combo:
        return (
            _minutes(float(combo.group(1)), int(combo.group(2))),
            text[: combo.start()] + " " + text[combo.end() :],
            None,
        )
    spaced = _HOURS_AND_MINUTES.search(text)
    if spaced:
        return (
            _minutes(float(spaced.group(1)), int(spaced.group(2))),
            text[: spaced.start()] + " " + text[spaced.end() :],
            None,
        )
    hours = _HOURS.search(text)
    if hours:
        return (
            _minutes(float(hours.group(1)), None),
            text[: hours.start()] + " " + text[hours.end() :],
            None,
        )
    mins = _MINUTES.search(text)
    if mins:
        return (
            _minutes(None, int(mins.group(1))),
            text[: mins.start()] + " " + text[mins.end() :],
            None,
        )
    for candidate in _UNKNOWN_UNIT.finditer(text):
        if candidate.group(2).casefold() in _NOT_A_UNIT:
            continue
        return (
            None,
            text[: candidate.start()] + " " + text[candidate.end() :],
            candidate.group(0),
        )
    return None, text, None


def _take_priority(text: str, words: Mapping[str, Sequence[str]]) -> tuple[str | None, str]:
    """First priority word that appears whole, in the settings' own key order."""
    for key, vocabulary in words.items():
        for word in vocabulary:
            match = re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text, re.I)
            if match:
                return key, text[: match.start()] + " " + text[match.end() :]
    return None, text


def _resolve_day(when: str, today: date) -> date | None:
    lowered = when.casefold()
    if lowered == "today":
        return today
    if lowered == "tomorrow":
        return today + timedelta(days=1)
    if lowered == "next week":
        return today + timedelta(days=7)
    try:
        return date.fromisoformat(lowered)
    except ValueError:
        pass
    weekday = _WEEKDAYS.get(lowered)
    if weekday is None:
        return None
    ahead = (weekday - today.isoweekday()) % 7
    # A weekday that is today still means today: the deadline is end of day, still ahead.
    return today + timedelta(days=ahead)


def _take_deadline(text: str, today: date) -> tuple[date | None, str]:
    match = _DEADLINE.search(text)
    if match is None:
        return None, text
    day = _resolve_day(match.group("when"), today)
    return day, text[: match.start()] + " " + text[match.end() :]


def _subject_meta(settings: AppSettings, key: str | None) -> dict[str, object]:
    if key is None:
        return {}
    for entry in settings.vocabulary:
        if entry.kind == "subject" and entry.key == key:
            return entry.meta
    return {}


def _subject(settings: AppSettings, text: str) -> tuple[str | None, dict[str, object]]:
    """First enabled subject whose keywords appear whole, in display order."""
    subjects = sorted(
        (entry for entry in settings.vocabulary if entry.kind == "subject" and entry.enabled),
        key=lambda entry: (entry.sort, entry.key),
    )
    for entry in subjects:
        keywords = entry.meta.get("keywords") or []
        if not isinstance(keywords, list):
            continue
        for keyword in keywords:
            if not isinstance(keyword, str) or not keyword.strip():
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(keyword.strip())}(?![a-z0-9])", text, re.I):
                return entry.key, entry.meta
    fallback = settings.task_defaults.subject_key
    return fallback, _subject_meta(settings, fallback)


def _tidied(text: str) -> str:
    """Drop the scraps a stripped fragment leaves behind, keeping a real em dash."""
    spaced = " ".join(_SEPARATORS.sub(" ", text).split())
    collapsed = _DASH_RUN.sub(" — ", spaced)
    return collapsed.strip(" —–-").strip()


def _estimate_on_grid(minutes: int | None, context: ParseContext) -> int | None:
    """Round to the slot grid; a value already on it is returned untouched."""
    if minutes is None:
        return None
    grid = context.settings.block_rules.slot_granularity_min
    if grid <= 1:
        return minutes
    return max(grid, round(minutes / grid) * grid)


def _calendar_for(meta: Mapping[str, object], context: ParseContext) -> tuple[UUID | None, bool]:
    """A subject's own default calendar — never another calendar (SET-3)."""
    raw_id = meta.get("default_calendar_id")
    if raw_id is not None:
        try:
            candidate = UUID(str(raw_id))
        except ValueError:
            candidate = None
        if candidate is not None and candidate in context.calendar_ids:
            return candidate, True
    raw_name = meta.get("default_calendar")
    if isinstance(raw_name, str):
        found = context.calendars_by_name.get(raw_name.strip().casefold())
        if found is not None:
            return found, True
    return None, False


def parse_line(
    text: str,
    *,
    context: ParseContext,
    row: int = 1,
    dependency: str | None = None,
) -> DraftRow:
    """Parse one line. ``row`` is its 1-based position in the paste."""
    settings = context.settings
    working = text.strip()
    issues: list[str] = []
    notes: list[str] = []

    est_min, working, unknown = _take_duration(working)
    if unknown is not None:
        issues.append("unknown_unit")
        notes.append(f'parsed "{unknown}" as unknown unit')
    priority_key, working = _take_priority(working, settings.task_defaults.inference.priority_words)
    deadline, working = _take_deadline(working, context.today)
    subject_key, meta = _subject(settings, working)

    calendar_id, calendar_inferred = _calendar_for(meta, context)
    if calendar_id is None:
        issues.append("no_calendar")
    est_on_grid = _estimate_on_grid(est_min, context)
    if est_on_grid is None:
        issues.append("missing_estimate")

    effort_key = meta.get("default_effort")
    return DraftRow(
        row=row,
        title=_tidied(working),
        est_min=est_on_grid,
        est_source="parsed" if est_on_grid is not None else None,
        priority_key=priority_key,
        deadline=deadline,
        subject_key=subject_key,
        calendar_id=calendar_id,
        calendar_inferred=calendar_inferred,
        effort_key=(
            effort_key if isinstance(effort_key, str) else settings.task_defaults.effort_key
        ),
        split_key=settings.task_defaults.split_key,
        depends_on_rows=[],
        notes="; ".join(notes),
        issues=issues,
        include=True,
    )


def _line_text(raw: str) -> str:
    """Strip a markdown bullet or a numbered prefix, keeping the rest verbatim."""
    return _NUMBERED.sub("", _BULLET.sub("", raw.strip())).strip()


def parse_rows(text: str, *, context: ParseContext) -> list[DraftRow]:
    """Split a paste into draft rows and link ``after <title>`` dependencies inside it."""
    drafts: list[DraftRow] = []
    references: list[tuple[int, str]] = []
    refs: dict[int, str] = {}
    for raw in text.splitlines():
        line = _line_text(raw)
        if not line:
            continue
        cells = [cell.strip() for cell in line.split("|")]
        title_cell, extra = cells[0], [cell for cell in cells[1:] if cell]
        combined = " ".join([title_cell, *extra])
        dependency: str | None = None
        match = _DEPENDENCY.search(combined)
        if match is not None:
            dependency = match.group("ref").strip()
            combined = combined[: match.start()] + " " + combined[match.end() :]
        draft = parse_line(combined, context=context, row=len(drafts) + 1, dependency=dependency)
        if not draft.title and dependency is not None:
            draft = draft.model_copy(update={"title": f"After {dependency}"})
        drafts.append(draft)
        references.append((draft.row, draft.title))
        if dependency is not None:
            refs[draft.row] = dependency

    # Dependencies resolve against the rows above only: a paste reads top to bottom, and a
    # forward reference would depend on a row the owner has not confirmed yet.
    for draft in drafts:
        ref = refs.get(draft.row)
        if ref is None:
            continue
        lowered = ref.casefold()
        for row_number, title in references:
            if row_number >= draft.row:
                break
            if title.casefold().startswith(lowered):
                draft.depends_on_rows = [row_number]
                break
    return drafts


def deadline_instant(day: date, settings: AppSettings, tz: ZoneInfo) -> datetime:
    """The instant a parsed deadline means: the configured time on that local day (SET-0)."""
    return datetime.combine(day, settings.task_defaults.inference.deadline_time, tzinfo=tz)
