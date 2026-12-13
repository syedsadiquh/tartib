"""First-run onboarding: step state and habit suggestions (BE-25, wireframe 05).

The state is four booleans in ``settings.general.onboarded_steps``; nothing else records
first run. The suggestions are a *read* of the calendars the owner already keeps: a
recurring series becomes a habit proposal, and nothing is created until the owner accepts
one through the ordinary ``POST /api/v1/habits``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.constants import ONBOARDING_WINDOW_PAD_MIN
from scheduler.integrations.google.factory import get_calendar_port
from scheduler.models import OWNER_ID, AppSetting, Calendar
from scheduler.schemas.onboarding import (
    HabitSuggestionOut,
    HabitSuggestionsOut,
    OnboardingStateOut,
)
from scheduler.schemas.settings import SettingsPatchIn
from scheduler.services import settings_admin
from scheduler.services.actor import ActorContext
from scheduler.services.settings import clear_settings_cache, get_settings

#: The first-run steps, in wireframe order.
STEPS: tuple[str, ...] = ("google", "location", "office_hours", "calendars_habits")


class OnboardingValidationError(RuntimeError):
    """A step name the wireframe does not have."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass
class _Series:
    """One recurring event collapsing the instances seen inside the window."""

    name: str
    weekdays: set[int] = field(default_factory=set)
    minutes: list[int] = field(default_factory=list)
    starts: list[time] = field(default_factory=list)
    ends: list[time] = field(default_factory=list)


def _general_version(session: Session) -> int:
    version = session.scalar(
        select(AppSetting.version).where(
            AppSetting.user_id == OWNER_ID, AppSetting.section == "general"
        )
    )
    if version is None:
        raise OnboardingValidationError("The general settings section is missing.", status=500)
    return int(version)


def state(session: Session) -> OnboardingStateOut:
    """Which steps are done, with a missing entry counting as not done."""
    stored = get_settings(session).general.onboarded_steps
    steps = {step: bool(stored.get(step, False)) for step in STEPS}
    return OnboardingStateOut(steps=steps, done=all(steps.values()))


def set_step(actor: ActorContext, session: Session, step: str, done: bool) -> OnboardingStateOut:
    """Mark one step done (or clear it) through the audited settings writer."""
    if step not in STEPS:
        raise OnboardingValidationError(f"Unknown onboarding step '{step}'.")
    current = dict(get_settings(session).general.onboarded_steps)
    current[step] = done
    settings_admin.patch(
        actor,
        session,
        "general",
        SettingsPatchIn(data={"onboarded_steps": current}, version=_general_version(session)),
    )
    clear_settings_cache(session)
    return state(session)


def _shift(value: time, delta: timedelta) -> time:
    """Move a clock time by ``delta`` across a throwaway date, so 00:10 − 30m works."""
    anchor = datetime.combine(date(2000, 1, 1), value, tzinfo=ZoneInfo("UTC")) + delta
    return anchor.time()


def _mode(values: list[time]) -> time:
    """The most common start time; ties break on the earliest time, never on dict order."""
    counts = Counter(values)
    return min(counts, key=lambda item: (-counts[item], item))


def habit_suggestions(session: Session) -> HabitSuggestionsOut:
    """Propose habits from the recurring series in the planning window (read-only)."""
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    window = settings.block_rules.planning_window_days
    today = now().astimezone(tz).date()
    time_min = datetime.combine(today, time.min, tzinfo=tz)
    time_max = time_min + timedelta(days=window)
    port = get_calendar_port(session)

    series: dict[str, _Series] = {}
    calendars = session.scalars(
        select(Calendar).where(Calendar.enabled.is_(True)).order_by(Calendar.google_calendar_id)
    ).all()
    for calendar in calendars:
        if not (calendar.read_meetings or calendar.writable):
            continue
        page = port.list_events(
            calendar.google_calendar_id, sync_token=None, time_min=time_min, time_max=time_max
        )
        for event in page.events:
            if event.recurring_event_id is None or event.status == "cancelled":
                continue
            if event.all_day or event.start_at is None or event.end_at is None:
                continue
            start = event.start_at.astimezone(tz)
            end = event.end_at.astimezone(tz)
            minutes = int((end - start).total_seconds() // 60)
            if minutes <= 0:
                continue
            entry = series.setdefault(event.recurring_event_id, _Series(event.summary))
            entry.weekdays.add(start.isoweekday())
            entry.minutes.append(minutes)
            entry.starts.append(start.time())
            entry.ends.append(end.time())

    pad = timedelta(minutes=ONBOARDING_WINDOW_PAD_MIN)
    proposed = [
        HabitSuggestionOut(
            name=entry.name,
            weekdays=sorted(entry.weekdays),
            ideal_min=int(median(entry.minutes)),
            min_min=min(settings.habit_defaults.min_min, int(median(entry.minutes))),
            not_before=_shift(min(entry.starts), -pad),
            not_after=_shift(max(entry.ends), pad),
            ideal_time=_mode(entry.starts),
        )
        for entry in series.values()
    ]
    return HabitSuggestionsOut(
        window_days=window,
        suggestions=sorted(proposed, key=lambda item: item.name.casefold()),
    )
