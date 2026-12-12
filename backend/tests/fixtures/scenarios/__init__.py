"""Named API/E2E datasets loaded only by the APP_ENV=test seed endpoint."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import OWNER_ID, Habit, PrayerInstance, Task
from scheduler.seed.seeder import seed
from scheduler.services.settings import get_settings


def reset_and_seed(session: Session) -> None:
    """Insert the owner, default settings and vocabulary after the endpoint clears data."""
    seed(session)


def add_task(
    session: Session,
    title: str,
    *,
    estimate: int | None = 60,
    state: str = "scheduled",
    source: str = "manual",
    priority: str | None = "medium",
    effort: str | None = "medium",
    subject: str | None = None,
    deadline: datetime | None = None,
) -> Task:
    """Insert a compact valid task row with normal actor attribution."""
    row = Task(
        user_id=OWNER_ID,
        title=title,
        notes="",
        est_min=estimate,
        priority_key=priority,
        deadline=deadline,
        effort_key=effort,
        split_key="auto",
        subject_key=subject,
        calendar_id=None,
        calendar_inferred=False,
        min_chunk_min=30 if estimate is not None else None,
        state=state,
        logged_min=0,
        deferred_until=None,
        flag_code=None,
        flag_reason=None,
        flag_short_min=None,
        flag_raised_at=None,
        flag_reminded_on=None,
        source=source,
        import_batch_id=None,
        recurrence=None,
        series_id=None,
        series_date=None,
        completed_at=None,
        archived_at=None,
        created_by="user",
        created_auto_approved=False,
        updated_by="user",
        updated_auto_approved=False,
    )
    session.add(row)
    return row


def add_habit(session: Session, name: str = "Daily reading") -> Habit:
    """Add one active weekday habit with seeded vocabulary keys."""
    settings = get_settings(session)
    local_day = now().astimezone(ZoneInfo(settings.general.timezone)).date()
    row = Habit(
        user_id=OWNER_ID,
        name=name,
        weekdays=[1, 2, 3, 4, 5],
        ideal_min=30,
        min_min=15,
        not_before=time(6),
        not_after=time(22),
        ideal_time=time(8),
        priority_key="medium",
        compressible=True,
        calendar_id=None,
        state="active",
        streak_current=0,
        streak_best=0,
        consecutive_skips=0,
        active_from=local_day,
        ended_at=None,
        archived_at=None,
        created_by="user",
        created_auto_approved=False,
        updated_by="user",
        updated_auto_approved=False,
    )
    session.add(row)
    return row


def add_qada(session: Session) -> PrayerInstance:
    """Add a prior-day pending qada for the prayer timeline scenario."""
    local_now = now().astimezone(UTC)
    day = local_now.date() - timedelta(days=1)
    anchor = datetime.combine(day, time(13), tzinfo=UTC)
    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=day,
        name="dhuhr",
        anchor_at=anchor,
        window_start=anchor,
        window_end=anchor + timedelta(hours=3),
        duration_min=10,
        computed_at=None,
        drift_min=None,
        drift_flag=False,
        state="qada",
        qada_index=1,
        prayed_at=None,
        prayed_by=None,
    )
    session.add(prayer)
    return prayer
