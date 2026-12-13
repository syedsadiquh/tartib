"""Inbound Google Calendar sync: meetings, user edits and stray events (IN-05).

OFF-2 says a meeting is an obstacle, CAL-2 says the app's own events are recognised
by their extended property, CAL-3 says a block the owner moved in Google is pinned
rather than fought over, and RPL-1 says a calendar change asks for a re-plan. This
module is where those four meet.

It takes the same advisory lock as planning and apply, so a sync never observes a
half-finished apply and an apply never sees a half-applied sync.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine.rules import RuleCode
from scheduler.integrations.google.factory import get_calendar_port
from scheduler.integrations.google.port import (
    CalendarEvent,
    CalendarPort,
    EventBody,
    GoogleApiError,
)
from scheduler.models import (
    OWNER_ID,
    Calendar,
    CalendarOrphan,
    EngineLog,
    ExternalEvent,
    Placement,
)
from scheduler.services import activity, jobs
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

#: GONE: the sync token is older than Google keeps, so the next pass is a full read.
SYNC_TOKEN_GONE = 410
OWNED_MARKER = "sch_app"
REPLAN_TRIGGER = "calendar_change"


@dataclass(frozen=True, slots=True)
class SyncSummary:
    """What one sync pass touched."""

    calendars: int = 0
    events: int = 0
    changed: int = 0
    owned: int = 0
    orphans: int = 0
    replan_queued: bool = False


def _lock(session: Session) -> None:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("plan"))))


def _calendars(session: Session) -> list[Calendar]:
    return list(
        session.scalars(
            select(Calendar)
            .where(
                Calendar.user_id == OWNER_ID,
                Calendar.enabled.is_(True),
                (Calendar.read_meetings.is_(True)) | (Calendar.writable.is_(True)),
            )
            .order_by(Calendar.summary)
        ).all()
    )


def _page(port: CalendarPort, row: Calendar, *, full: bool, window: int) -> Any:
    """Read one calendar, falling back to a full window when the token is stale."""
    if full:
        return port.list_events(
            row.google_calendar_id,
            sync_token=None,
            time_min=now() - timedelta(days=1),
            time_max=now() + timedelta(days=window + 1),
        )
    try:
        return port.list_events(
            row.google_calendar_id, sync_token=row.sync_token, time_min=None, time_max=None
        )
    except GoogleApiError as exc:
        if exc.status != SYNC_TOKEN_GONE:
            raise
        row.sync_token = None
        return port.list_events(
            row.google_calendar_id,
            sync_token=None,
            time_min=now() - timedelta(days=1),
            time_max=now() + timedelta(days=window + 1),
        )


def _placement(session: Session, event: CalendarEvent) -> Placement | None:
    """Find the placement an app-owned event belongs to, by `sch_pid` then by event id."""
    raw = event.private.get("sch_pid")
    if raw:
        try:
            row = session.get(Placement, UUID(raw))
        except ValueError:
            row = None
        if row is not None:
            return row
    return session.scalar(
        select(Placement).where(
            Placement.google_event_id == event.id, Placement.user_id == OWNER_ID
        )
    )


def _record_orphan(
    actor: ActorContext, session: Session, row: Calendar, event: CalendarEvent
) -> None:
    """Remember a stray app event; it is deleted only through a reviewed change (IN-05)."""
    existing = session.get(CalendarOrphan, event.id)
    if existing is None:
        session.add(
            CalendarOrphan(
                google_event_id=event.id,
                user_id=OWNER_ID,
                calendar_id=row.id,
                start_at=event.start_at or now(),
                end_at=event.end_at or now(),
                summary=event.summary,
            )
        )
        activity.record(
            actor,
            session,
            "calendar",
            row.id,
            "orphan",
            f"Stray Tartib event on {row.summary}: {event.summary}",
            {"google_event_id": event.id},
        )
        return
    existing.calendar_id = row.id
    existing.start_at = event.start_at or existing.start_at
    existing.end_at = event.end_at or existing.end_at
    existing.summary = event.summary


def _log_pinned(actor: ActorContext, session: Session, placement: Placement) -> None:
    session.add(
        EngineLog(
            user_id=OWNER_ID,
            rule=RuleCode.PINNED_LEFT_ALONE.value,
            category="pin",
            subject_type="placement",
            subject_id=placement.id,
            title=str(RuleCode.PINNED_LEFT_ALONE.value).replace("_", " ").capitalize(),
            detail="You moved this block in Google Calendar; the engine treats it as pinned.",
            effect={
                "start": placement.start_at.isoformat(),
                "end": placement.end_at.isoformat(),
            },
            actor=actor.actor,
            auto_approved=actor.auto_approved,
        )
    )


def _handle_owned(
    actor: ActorContext, session: Session, row: Calendar, event: CalendarEvent
) -> bool:
    """Reconcile one app-owned event; returns True when the schedule changed."""
    placement = _placement(session, event)
    if placement is None:
        if event.status == "cancelled":
            session.execute(
                delete(CalendarOrphan).where(CalendarOrphan.google_event_id == event.id)
            )
            return False
        _record_orphan(actor, session, row, event)
        return False
    session.execute(delete(CalendarOrphan).where(CalendarOrphan.google_event_id == event.id))

    if event.status == "cancelled":
        if placement.status != "removed":
            placement.status = "removed"
            activity.record(
                actor,
                session,
                placement.ref_type,
                placement.ref_id,
                "deleted_in_google",
                f"{event.summary or 'Block'} was deleted in Google Calendar",
                {"placement_id": str(placement.id), "kind": placement.kind},
            )
            return True
        return False

    if event.start_at is None or event.end_at is None:
        return False
    fingerprint = event.private.get("sch_fp")
    if fingerprint and fingerprint == EventBody.fingerprint_for(event.start_at, event.end_at):
        return False  # ours, untouched

    if placement.status == "removed":
        placement.status = "active"
    placement.start_at = event.start_at
    placement.end_at = event.end_at
    placement.local_date = event.start_at.date()
    placement.owner = "user"
    placement.pinned = True
    placement.fingerprint = EventBody.fingerprint_for(event.start_at, event.end_at)
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "moved_in_google",
        f"{event.summary or 'Block'} was moved in Google Calendar and is now pinned",
        {
            "placement_id": str(placement.id),
            "start": event.start_at.isoformat(),
            "end": event.end_at.isoformat(),
        },
    )
    _log_pinned(actor, session, placement)
    return True


def _upsert_external(
    actor: ActorContext, session: Session, row: Calendar, event: CalendarEvent
) -> bool:
    """Store (or drop) one meeting so the planner treats it as busy or free (OFF-2)."""
    existing = session.scalar(
        select(ExternalEvent).where(
            ExternalEvent.calendar_id == row.id, ExternalEvent.google_event_id == event.id
        )
    )
    declined = event.response_status == "declined"
    if event.status == "cancelled" or declined or event.start_at is None or event.end_at is None:
        if existing is None:
            return False
        session.delete(existing)
        return True

    if existing is None:
        session.add(
            ExternalEvent(
                calendar_id=row.id,
                google_event_id=event.id,
                summary=event.summary,
                start_at=event.start_at,
                end_at=event.end_at,
                all_day=event.all_day,
                transparency=event.transparency,
                response_status=event.response_status,
                cancelled=False,
                etag=event.etag,
            )
        )
        activity.record(
            actor,
            session,
            "calendar",
            row.id,
            "meeting",
            f"{event.summary or 'Meeting'} added from {row.summary}",
            {"google_event_id": event.id, "start": event.start_at.isoformat()},
        )
        return True

    changed = (existing.start_at, existing.end_at, existing.summary) != (
        event.start_at,
        event.end_at,
        event.summary,
    )
    existing.start_at = event.start_at
    existing.end_at = event.end_at
    existing.summary = event.summary
    existing.all_day = event.all_day
    existing.transparency = event.transparency
    existing.response_status = event.response_status
    existing.etag = event.etag
    existing.cancelled = False
    return changed


def sync_all(actor: ActorContext, session: Session) -> SyncSummary:
    """Read every relevant calendar incrementally and reconcile what changed."""
    _lock(session)
    settings = get_settings(session)
    window = settings.block_rules.planning_window_days
    port = get_calendar_port(session)

    calendars = 0
    events = 0
    changed = 0
    owned = 0
    orphans = 0
    for row in _calendars(session):
        page = _page(port, row, full=row.sync_token is None, window=window)
        calendars += 1
        for event in page.events:
            events += 1
            if event.private.get(OWNED_MARKER) == "1":
                if _handle_owned(actor, session, row, event):
                    owned += 1
                    changed += 1
                elif session.get(CalendarOrphan, event.id) is not None:
                    orphans += 1
                continue
            if row.read_meetings and _upsert_external(actor, session, row, event):
                changed += 1
        row.sync_token = page.next_sync_token
        row.last_synced_at = now()
    session.flush()

    replan = changed > 0
    if replan:
        jobs.enqueue_replan(session, REPLAN_TRIGGER, settings.block_rules.replan_debounce_sec)
    return SyncSummary(
        calendars=calendars,
        events=events,
        changed=changed,
        owned=owned,
        orphans=orphans,
        replan_queued=replan,
    )


def sync_calendar_by_id(actor: ActorContext, session: Session, calendar_id: UUID) -> SyncSummary:
    """Sync one calendar on demand (``POST /sync/calendar`` with a body)."""
    row = session.scalar(
        select(Calendar).where(Calendar.user_id == OWNER_ID, Calendar.id == calendar_id)
    )
    if row is None:
        raise LookupError(f"Calendar {calendar_id} does not exist")
    if not row.enabled:
        return SyncSummary(calendars=0, events=0, changed=0, owned=0, orphans=0)
    settings = get_settings(session)
    window = settings.block_rules.planning_window_days
    _lock(session)
    port = get_calendar_port(session)
    page = _page(port, row, full=row.sync_token is None, window=window)
    changed = 0
    owned = 0
    for event in page.events:
        if event.private.get(OWNED_MARKER) == "1":
            if _handle_owned(actor, session, row, event):
                owned += 1
                changed += 1
            continue
        if row.read_meetings and _upsert_external(actor, session, row, event):
            changed += 1
    row.sync_token = page.next_sync_token
    row.last_synced_at = now()
    session.flush()
    if changed:
        jobs.enqueue_replan(session, REPLAN_TRIGGER, settings.block_rules.replan_debounce_sec)
    return SyncSummary(
        calendars=1,
        events=len(page.events),
        changed=changed,
        owned=owned,
        replan_queued=changed > 0,
    )


def pending_orphans(session: Session) -> list[CalendarOrphan]:
    """Stray events awaiting a reviewed delete (the plan run turns these into changes)."""
    return list(
        session.scalars(
            select(CalendarOrphan)
            .where(CalendarOrphan.user_id == OWNER_ID)
            .order_by(CalendarOrphan.found_at)
        ).all()
    )
