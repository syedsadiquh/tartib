"""Google push channels: open, verify, renew and stop (IN-15, D-29, CAL-4).

A ``calendar_watch`` row is healthy while ``stopped_at`` is null and it expires more than
``GOOGLE_WATCH_RENEW_HOURS`` from now. While every calendar that matters has a healthy
watch, Google rings ``POST /api/v1/google/webhook`` instead of waiting for the poll.
When Google refuses the address (a 4xx), no row is written, one warning is logged, and the
worker falls back to ``GOOGLE_WATCH_FALLBACK_INTERVAL_MIN``: the absence of a healthy
watch *is* the fallback signal, so it needs no extra flag to keep in step.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import (
    API_PREFIX,
    GOOGLE_CHANNEL_TOKEN_BYTES,
    GOOGLE_WATCH_FALLBACK_INTERVAL_MIN,
    GOOGLE_WATCH_RENEW_HOURS,
    GOOGLE_WATCH_TTL_SEC,
)
from scheduler.integrations.google.factory import get_calendar_port
from scheduler.integrations.google.port import CalendarPort, GoogleApiError
from scheduler.models import Calendar, CalendarWatch
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WatchSummary:
    """What one renewal pass did, for the worker log and tests."""

    calendars: int
    opened: int
    renewed: int
    failed: int


def webhook_address() -> str:
    """The public URL Google posts notifications to."""
    return f"{get_env().API_PUBLIC_URL.rstrip('/')}{API_PREFIX}/google/webhook"


def token_hash(token: str) -> bytes:
    """Hash a channel token; the token itself is never stored."""
    return hashlib.sha256(token.encode()).digest()


def _renew_threshold() -> datetime:
    return now() + timedelta(hours=GOOGLE_WATCH_RENEW_HOURS)


def required_calendars(session: Session) -> list[Calendar]:
    """Calendars whose changes we care about: enabled and either read or written."""
    return list(
        session.scalars(
            select(Calendar)
            .where(
                Calendar.enabled.is_(True),
                (Calendar.read_meetings.is_(True)) | (Calendar.writable.is_(True)),
            )
            .order_by(Calendar.google_calendar_id)
        ).all()
    )


def open_watches(session: Session, calendar: Calendar) -> list[CalendarWatch]:
    """Channels for ``calendar`` that were never stopped, oldest expiry first."""
    return list(
        session.scalars(
            select(CalendarWatch)
            .where(
                CalendarWatch.calendar_id == calendar.id,
                CalendarWatch.stopped_at.is_(None),
            )
            .order_by(CalendarWatch.expires_at)
        ).all()
    )


def healthy_watches(session: Session, calendar: Calendar) -> list[CalendarWatch]:
    """Open channels that are not close to expiry."""
    threshold = _renew_threshold()
    return [watch for watch in open_watches(session, calendar) if watch.expires_at > threshold]


def watches_are_healthy(session: Session) -> bool:
    """True when every required calendar has a channel we do not need to renew."""
    calendars = required_calendars(session)
    if not calendars:
        return True
    return all(healthy_watches(session, calendar) for calendar in calendars)


def sync_interval_minutes(session: Session) -> int:
    """Polling interval: the configured one, or the 1-minute fallback (IN-15 step 4)."""
    configured = get_settings(session).google.sync_interval_min
    if watches_are_healthy(session):
        return configured
    return min(configured, GOOGLE_WATCH_FALLBACK_INTERVAL_MIN)


def _stop(port: CalendarPort, watch: CalendarWatch) -> None:
    """Stop one channel; an already-expired channel is not a failure."""
    try:
        port.stop_channel(watch.channel_id, watch.resource_id)
    except GoogleApiError as error:
        if error.status != 404:
            raise
    watch.stopped_at = now()


def _open(
    port: CalendarPort,
    session: Session,
    calendar: Calendar,
    address: str,
) -> str:
    """Open one channel and store it; returns ``"opened"``, ``"renewed"`` or ``"failed"``."""
    token = secrets.token_urlsafe(GOOGLE_CHANNEL_TOKEN_BYTES)
    existing = open_watches(session, calendar)
    try:
        handle = port.watch_events(
            calendar.google_calendar_id,
            channel_id=str(uuid4()),
            address=address,
            token=token,
            ttl_seconds=GOOGLE_WATCH_TTL_SEC,
        )
    except GoogleApiError as error:
        # No row is written: the absence of a healthy watch *is* the fallback signal.
        logger.warning(
            "google watch refused for %s (HTTP %s); polling falls back to %d min",
            calendar.google_calendar_id,
            error.status,
            GOOGLE_WATCH_FALLBACK_INTERVAL_MIN,
        )
        return "failed"
    session.add(
        CalendarWatch(
            user_id=calendar.user_id,
            channel_id=handle.channel_id,
            calendar_id=calendar.id,
            resource_id=handle.resource_id,
            token_hash=token_hash(token),
            expires_at=handle.expires_at,
        )
    )
    session.flush()
    # Exactly one live channel per calendar: a stale one is stopped as soon as its
    # replacement exists, so a late notification cannot mutate state the new channel owns.
    for stale in existing:
        _stop(port, stale)
    return "renewed" if existing else "opened"


def ensure_watches(actor: ActorContext, session: Session) -> WatchSummary:
    """Open or renew one channel per required calendar (IN-15 steps 1 and 4)."""
    del actor  # the watch table carries no ``*_by`` column; nothing to stamp
    port = get_calendar_port(session)
    address = webhook_address()
    outcomes: dict[str, int] = {"opened": 0, "renewed": 0, "failed": 0}
    looked_at = 0
    for calendar in required_calendars(session):
        looked_at += 1
        if healthy_watches(session, calendar):
            continue
        outcomes[_open(port, session, calendar, address)] += 1
    return WatchSummary(
        calendars=looked_at,
        opened=outcomes["opened"],
        renewed=outcomes["renewed"],
        failed=outcomes["failed"],
    )


def stop_all(actor: ActorContext, session: Session) -> int:
    """Stop every open channel — the Google account is leaving (IN-15 step 5)."""
    del actor
    port = get_calendar_port(session)
    stopped = 0
    for watch in session.scalars(
        select(CalendarWatch).where(CalendarWatch.stopped_at.is_(None))
    ).all():
        _stop(port, watch)
        stopped += 1
    session.flush()
    return stopped


def calendar_for_notification(
    session: Session, channel_id: str, token: str | None
) -> Calendar | None:
    """Resolve a webhook call to its calendar, or ``None`` to answer 404.

    Unknown channel, a stopped channel and a token mismatch are indistinguishable to the
    caller: Google must learn nothing about which part of the check failed.
    """
    if not token:
        return None
    watch = session.get(CalendarWatch, channel_id)
    if watch is None or watch.stopped_at is not None:
        return None
    if not hmac.compare_digest(token_hash(token), watch.token_hash):
        return None
    return session.get(Calendar, watch.calendar_id)
