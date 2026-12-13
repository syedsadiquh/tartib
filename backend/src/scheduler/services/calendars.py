"""Discover calendars, resolve their names and route blocks to them (IN-03, SET-2..4).

Discovery is idempotent: calendars are upserted by ``google_calendar_id``, a new one
arrives with ``read_meetings`` and ``writable`` both false (no guessing, SET-3), and a
name that still has no match simply stays unresolved instead of picking a near miss.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.integrations.google.calendars import fetch_calendars
from scheduler.models import OWNER_ID, Calendar, VocabItem
from scheduler.schemas.calendars import (
    CalendarOut,
    CalendarPatchIn,
    DiscoveryOut,
    RoutingKind,
    RoutingRowOut,
)
from scheduler.schemas.settings import SettingsPatchIn
from scheduler.schemas.vocab import VocabPatchIn
from scheduler.services import audit, settings_admin, vocab
from scheduler.services.actor import ActorContext
from scheduler.services.settings import clear_settings_cache, get_settings

#: Google roles that may carry a write (SET-2); anything else stays read-only.
WRITABLE_ROLES = frozenset({"owner", "writer"})
#: ``calendars.seed_names`` role → the setting it resolves into.
ROUTE_FIELDS: dict[str, str] = {
    "prayers": "prayers_calendar_id",
    "habits": "habits_calendar_id",
}


class CalendarValidationError(ValueError):
    """A calendar request reached the service but violates a routing rule."""

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        status: int = 422,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status = status


def _snapshot(row: Calendar) -> dict[str, Any]:
    return {
        "summary": row.summary,
        "color": row.color,
        "access_role": row.access_role,
        "label": row.label,
        "read_meetings": row.read_meetings,
        "writable": row.writable,
        "treat_as_busy": row.treat_as_busy,
        "enabled": row.enabled,
    }


def _calendars(session: Session) -> list[Calendar]:
    return list(
        session.scalars(
            select(Calendar).where(Calendar.user_id == OWNER_ID).order_by(Calendar.summary)
        ).all()
    )


def _settings_version(session: Session) -> int:
    from scheduler.models import AppSetting

    version = session.scalar(
        select(AppSetting.version).where(
            AppSetting.user_id == OWNER_ID, AppSetting.section == "calendars"
        )
    )
    if version is None:
        raise CalendarValidationError(
            "SETTINGS_NOT_SEEDED", "The calendars settings section is missing.", status=500
        )
    return int(version)


def _is_resolved(value: object) -> bool:
    """A route is resolved when it holds a calendar id, not a calendar name."""
    if not isinstance(value, str) or not value:
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def resolve_names(actor: ActorContext, session: Session) -> dict[str, str]:
    """Resolve seeded calendar names and subject defaults to ids by exact summary match.

    A name that matches no calendar stays a name, which the routing table shows as
    "unrouted" (SET-3). Resolution runs on every discovery pass, so a calendar created
    in Google later still wires itself up.
    """
    settings = get_settings(session)
    by_name = {row.summary.strip().casefold(): row for row in _calendars(session)}
    resolved: dict[str, str] = {}

    updates: dict[str, str] = {}
    for role, field in ROUTE_FIELDS.items():
        if getattr(settings.calendars, field) is not None:
            continue
        name = settings.calendars.seed_names.get(role)
        if not name:
            continue
        row = by_name.get(name.strip().casefold())
        if row is None:
            continue
        updates[field] = str(row.id)
        resolved[f"{role}_calendar_id"] = row.summary

    if updates:
        settings_admin.patch(
            actor,
            session,
            "calendars",
            SettingsPatchIn(data=updates, version=_settings_version(session)),
        )
        clear_settings_cache(session)

    subjects = session.scalars(
        select(VocabItem)
        .where(VocabItem.user_id == OWNER_ID, VocabItem.kind == "subject")
        .order_by(VocabItem.sort, VocabItem.key)
    ).all()
    for item in subjects:
        current = item.meta.get("default_calendar")
        if current is None or _is_resolved(current):
            continue
        if not isinstance(current, str):
            continue
        row = by_name.get(current.strip().casefold())
        if row is None:
            continue
        vocab.patch(
            actor,
            session,
            "subject",
            item.id,
            VocabPatchIn(meta={**item.meta, "default_calendar": str(row.id)}),
        )
        resolved[f"subject:{item.key}"] = row.summary
    return resolved


def discover(actor: ActorContext, session: Session) -> DiscoveryOut:
    """Upsert every calendar on the connected account, then resolve routing names."""
    infos = fetch_calendars(session)
    existing = {row.google_calendar_id: row for row in _calendars(session)}
    created = 0
    updated = 0
    for info in infos:
        row = existing.get(info.id)
        color = info.color or ""
        if row is None:
            session.add(
                Calendar(
                    user_id=OWNER_ID,
                    google_calendar_id=info.id,
                    summary=info.summary,
                    color=color,
                    access_role=info.access_role,
                )
            )
            created += 1
            continue
        changed = (row.summary, row.color, row.access_role) != (
            info.summary,
            color,
            info.access_role,
        )
        row.summary = info.summary
        row.color = color
        row.access_role = info.access_role
        if row.writable and info.access_role not in WRITABLE_ROLES:
            row.writable = False
        if changed:
            updated += 1
    session.flush()

    resolved = resolve_names(actor, session)
    audit.record(
        actor,
        session,
        "calendars",
        "discover",
        None,
        {"calendars": len(infos), "created": created, "updated": updated, "resolved": resolved},
    )
    session.flush()
    return DiscoveryOut(calendars=len(infos), created=created, updated=updated, resolved=resolved)


def list_calendars(session: Session) -> list[CalendarOut]:
    """SET-2: every discovered calendar with its routing flags."""
    return [CalendarOut.model_validate(row) for row in _calendars(session)]


def _load(session: Session, calendar_id: UUID) -> Calendar:
    row = session.scalar(
        select(Calendar)
        .where(Calendar.user_id == OWNER_ID, Calendar.id == calendar_id)
        .with_for_update()
    )
    if row is None:
        raise CalendarValidationError(
            "CALENDAR_NOT_FOUND", f"Calendar {calendar_id} does not exist.", status=404
        )
    return row


def patch_calendar(
    actor: ActorContext, session: Session, calendar_id: UUID, payload: CalendarPatchIn
) -> CalendarOut:
    """Update one calendar's routing flags; a read-only calendar can never be writable."""
    row = _load(session, calendar_id)
    before = _snapshot(row)
    if payload.writable and row.access_role not in WRITABLE_ROLES:
        raise CalendarValidationError(
            "CALENDAR_NOT_WRITABLE",
            f"This calendar is read-only on the Google account (role '{row.access_role}').",
            {"access_role": row.access_role},
        )
    for field in ("label", "read_meetings", "writable", "treat_as_busy", "enabled"):
        value = getattr(payload, field)
        if value is not None:
            setattr(row, field, value)
    after = _snapshot(row)
    if before != after:
        audit.record(actor, session, "calendars", "update", before, after)
        session.flush()
    return CalendarOut.model_validate(row)


def routing_table(session: Session) -> list[RoutingRowOut]:
    """Rows for prayers, qada, habits and every subject, with their calendar or `null`."""
    settings = get_settings(session)
    routes = settings.calendars
    by_id = {row.id: row.summary for row in _calendars(session)}
    rows: list[RoutingRowOut] = []

    def add(kind: RoutingKind, key: str, label: str, calendar_id: UUID | None) -> None:
        rows.append(
            RoutingRowOut(
                kind=kind,
                key=key,
                label=label,
                calendar_id=calendar_id,
                calendar_name=by_id.get(calendar_id) if calendar_id is not None else None,
            )
        )

    prayers = routes.prayers_calendar_id
    add("prayers", "prayers", "Prayers", prayers)
    add("qada", "qada", "Qada", routes.qada_calendar_id or prayers)
    add("habits", "habits", "Habits", routes.habits_calendar_id)

    subjects = session.scalars(
        select(VocabItem)
        .where(VocabItem.user_id == OWNER_ID, VocabItem.kind == "subject")
        .order_by(VocabItem.sort, VocabItem.key)
    ).all()
    for item in subjects:
        raw = item.meta.get("default_calendar")
        calendar_id = UUID(str(raw)) if _is_resolved(raw) else None
        add("subject", item.key, item.label, calendar_id)
    return rows
