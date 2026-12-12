"""Prayer instances and user prayer actions (BE-12, PRY-1..8)."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine.timeutil import ceil_to_grid
from scheduler.integrations.google import get_calendar_port
from scheduler.integrations.google.port import EventBody
from scheduler.integrations.prayer_times import (
    FLAG_DRIFT_UNVERIFIED,
    FLAG_LOCATION_MISSING,
    FLAG_TIMES_UNAVAILABLE,
    AlAdhanTimes,
    PrayerDay,
    PrayerTimes,
    PrayerTimesError,
    PrayerTimesInvalid,
)
from scheduler.models import OWNER_ID, Calendar, Placement, PrayerInstance
from scheduler.schemas.prayers import (
    PrayerBlockOut,
    PrayerDayOut,
    PrayerDriftOut,
    PrayerOut,
)
from scheduler.schemas.undo import UndoOut
from scheduler.services import activity, calendar_writer, jobs, undo
from scheduler.services.actor import ActorContext
from scheduler.services.calendar_writer import ApplyFailed, Op
from scheduler.services.settings import AppSettings, get_settings
from scheduler.services.settings_models import PrayerConfig

_PORT_CACHE_KEY = "scheduler.prayer_times"


class PrayerValidationError(ValueError):
    """A user prayer action violates the current prayer state."""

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


class PrayerTimesReadError(ValueError):
    """A prayer times error translated at the service boundary."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status = 502


def _port(session: Session, settings: AppSettings) -> PrayerTimes:
    """Keep the AlAdhan cache for the lifetime of the request session."""
    cached = session.info.get(_PORT_CACHE_KEY)
    if cached is None:
        cached = AlAdhanTimes(tz=ZoneInfo(settings.general.timezone))
        session.info[_PORT_CACHE_KEY] = cached
    return cached


def _configs_for_day(settings: AppSettings, day: date) -> list[PrayerConfig]:
    configs = {config.name: config for config in settings.prayers.prayers if config.enabled}
    if day.isoweekday() == 5 and settings.prayers.jummah_overrides_dhuhr:
        jummah = configs.get("jummah")
        if jummah is not None:
            configs.pop("dhuhr", None)
    else:
        configs.pop("jummah", None)
    return [configs[name] for name in sorted(configs)]


def _local_datetime(day: date, clock: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, clock, tzinfo=tz)


def _day_times(
    dates: list[date], settings: AppSettings, port: PrayerTimes | None
) -> tuple[dict[date, PrayerDay], dict[date, set[str]]]:
    """Fetch computed values once; missing location flags computed prayers only."""
    computed = any(
        config.enabled and config.mode == "computed" for config in settings.prayers.prayers
    )
    if not computed:
        return {}, {}
    if settings.prayers.latitude is None or settings.prayers.longitude is None:
        return {}, {day: {FLAG_LOCATION_MISSING} for day in dates}
    try:
        report = (port or _port_for_settings(settings)).times(dates, settings.prayers)
    except PrayerTimesInvalid:
        raise
    except PrayerTimesError as exc:
        if exc.code not in {FLAG_LOCATION_MISSING, FLAG_DRIFT_UNVERIFIED, FLAG_TIMES_UNAVAILABLE}:
            raise
        return {}, {day: {exc.code} for day in dates}
    return report, {day: set(report.get(day, PrayerDay({})).flags) for day in dates}


def _port_for_settings(settings: AppSettings) -> PrayerTimes:
    """Fallback used by direct service callers; routes pass a session-cached port."""
    return AlAdhanTimes(tz=ZoneInfo(settings.general.timezone))


def ensure_instances(
    session: Session,
    dates: list[date] | tuple[date, ...],
    *,
    prayer_times: PrayerTimes | None = None,
    _time_results: tuple[dict[date, PrayerDay], dict[date, set[str]]] | None = None,
) -> dict[date, list[PrayerInstance]]:
    """Upsert enabled prayer rows for dates without changing a prayed row's state."""
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    days = sorted(set(dates))
    reports, flags_by_day = _time_results or _day_times(
        days, settings, prayer_times or _port(session, settings)
    )
    rows_by_day: dict[date, list[PrayerInstance]] = {}
    for day in days:
        report = reports.get(day)
        rows: list[PrayerInstance] = []
        for config in _configs_for_day(settings, day):
            reference_at: datetime | None = None
            drift_min: int | None = None
            computed_at: datetime | None = None
            if config.mode == "computed":
                if report is None:
                    continue
                reference_at = report.times.get(config.name.capitalize())
                if reference_at is None:
                    flags_by_day.setdefault(day, set()).add("PRAYER_TIMES_UNAVAILABLE")
                    continue
                anchor = reference_at + timedelta(minutes=config.computed_offset_min)
                drift_min = report.drift_min.get(config.name.capitalize())
                computed_at = now()
            else:
                assert config.fixed_time is not None
                anchor = _local_datetime(day, config.fixed_time, tz)
                if report is not None:
                    reference_at = report.times.get(config.name.capitalize())

            existing = session.scalar(
                select(PrayerInstance)
                .where(
                    PrayerInstance.user_id == OWNER_ID,
                    PrayerInstance.date == day,
                    PrayerInstance.name == config.name,
                )
                .with_for_update()
            )
            values = {
                "anchor_at": anchor,
                "window_start": anchor + timedelta(minutes=config.window_start_offset_min),
                "window_end": anchor + timedelta(minutes=config.window_end_offset_min),
                "duration_min": config.duration_min,
                "computed_at": computed_at,
                "drift_min": drift_min,
                "drift_flag": drift_min is not None
                and drift_min > settings.prayers.drift_threshold_min,
            }
            if existing is None:
                existing = PrayerInstance(
                    user_id=OWNER_ID,
                    date=day,
                    name=config.name,
                    **values,
                )
                session.add(existing)
            elif existing.state != "prayed":
                for name, value in values.items():
                    setattr(existing, name, value)
            rows.append(existing)
        rows_by_day[day] = rows
    session.flush()
    return rows_by_day


def _placement(session: Session, prayer: PrayerInstance) -> Placement | None:
    return session.scalar(
        select(Placement)
        .where(
            Placement.user_id == OWNER_ID,
            Placement.ref_type == "prayer",
            Placement.ref_id == prayer.id,
            Placement.status == "active",
        )
        .order_by(Placement.start_at, Placement.id)
        .limit(1)
    )


def _prayer_out(
    session: Session,
    prayer: PrayerInstance,
    settings: AppSettings,
    *,
    flags: set[str] | None = None,
    report: PrayerDay | None = None,
    current: datetime | None = None,
    is_next: bool = False,
) -> PrayerOut:
    placement = _placement(session, prayer)
    instant = current or now()
    block = (
        PrayerBlockOut(start=placement.start_at, end=placement.end_at)
        if placement is not None
        else None
    )
    next_at = placement.start_at if placement is not None else prayer.anchor_at
    countdown = (
        max(0, int((next_at - instant).total_seconds() // 60)) if prayer.state != "prayed" else None
    )
    config = next((item for item in settings.prayers.prayers if item.name == prayer.name), None)
    rule = (
        f"Fit within the prayer window, protecting {config.edge_min} minutes at both edges."
        if config is not None
        else "Prayer is protected from other scheduled work."
    )
    reference = report.times.get(prayer.name.capitalize()) if report is not None else None
    per_prayer_flags = sorted(flags or ())
    if prayer.drift_flag and "PRAYER_DRIFT" not in per_prayer_flags:
        per_prayer_flags.append("PRAYER_DRIFT")
    return PrayerOut(
        id=prayer.id,
        name=prayer.name,
        label=prayer.name.capitalize(),
        anchor=prayer.anchor_at,
        window=PrayerBlockOut(start=prayer.window_start, end=prayer.window_end),
        block=block,
        state=prayer.state,  # type: ignore[arg-type]
        qada_index=prayer.qada_index,
        drift=PrayerDriftOut(
            source=report.source if report is not None else None,
            reference_at=reference,
            drift_min=prayer.drift_min,
            drift_flag=prayer.drift_flag,
            flags=per_prayer_flags,
        ),
        next=is_next,
        countdown_min=countdown,
        rule=rule,
    )


def list_day(
    session: Session,
    day: date,
    *,
    prayer_times: PrayerTimes | None = None,
) -> PrayerDayOut:
    settings = get_settings(session)
    try:
        reports, flags_by_day = _day_times(
            [day], settings, prayer_times or _port(session, settings)
        )
    except PrayerTimesError as exc:
        raise PrayerTimesReadError(exc.code, str(exc)) from exc
    instances = ensure_instances(
        session,
        [day],
        prayer_times=prayer_times or _port(session, settings),
        _time_results=(reports, flags_by_day),
    )[day]
    return _assemble_day(
        session, day, instances, settings, reports.get(day), flags_by_day.get(day, set())
    )


def _assemble_day(
    session: Session,
    day: date,
    instances: list[PrayerInstance],
    settings: AppSettings,
    report: PrayerDay | None,
    day_flags: set[str],
) -> PrayerDayOut:
    current = now().astimezone(ZoneInfo(settings.general.timezone))
    upcoming = [
        (
            placement.start_at
            if (placement := _placement(session, row)) is not None
            else row.anchor_at,
            row,
        )
        for row in instances
        if row.state != "prayed"
    ]
    eligible = [(at, row) for at, row in upcoming if at >= current]
    next_id = min(eligible, key=lambda item: (item[0], str(item[1].id)))[1].id if eligible else None
    prayers = [
        _prayer_out(
            session,
            row,
            settings,
            flags=day_flags,
            report=report,
            current=current,
            is_next=row.id == next_id,
        )
        for row in sorted(instances, key=lambda item: (item.anchor_at, item.name, str(item.id)))
    ]
    return PrayerDayOut(date=day, prayers=prayers, flags=sorted(day_flags))


def list_week(
    session: Session,
    start: date,
    *,
    prayer_times: PrayerTimes | None = None,
) -> list[PrayerDayOut]:
    settings = get_settings(session)
    dates = [start + timedelta(days=offset) for offset in range(7)]
    try:
        reports, flags_by_day = _day_times(
            dates, settings, prayer_times or _port(session, settings)
        )
    except PrayerTimesError as exc:
        raise PrayerTimesReadError(exc.code, str(exc)) from exc
    rows_by_day = ensure_instances(
        session,
        dates,
        prayer_times=prayer_times or _port(session, settings),
        _time_results=(reports, flags_by_day),
    )
    return [
        _assemble_day(
            session,
            day,
            rows_by_day[day],
            settings,
            reports.get(day),
            flags_by_day.get(day, set()),
        )
        for day in dates
    ]


def to_prayer_out(session: Session, prayer: PrayerInstance) -> PrayerOut:
    """Render one already-loaded prayer after an action without another times lookup."""
    settings = get_settings(session)
    return _prayer_out(session, prayer, settings, current=now())


def _load(session: Session, prayer_id: UUID) -> PrayerInstance | None:
    return session.scalar(
        select(PrayerInstance)
        .where(PrayerInstance.id == prayer_id, PrayerInstance.user_id == OWNER_ID)
        .with_for_update()
    )


def _snapshot(prayer: PrayerInstance, placement: Placement | None) -> dict[str, Any]:
    return {
        "prayer": {
            "id": str(prayer.id),
            "state": prayer.state,
            "prayed_at": prayer.prayed_at.isoformat() if prayer.prayed_at else None,
            "prayed_by": prayer.prayed_by,
        },
        "placement": (
            {
                "id": str(placement.id),
                "start_at": placement.start_at.isoformat(),
                "end_at": placement.end_at.isoformat(),
                "local_date": placement.local_date.isoformat(),
                "status": placement.status,
                "owner": placement.owner,
                "pinned": placement.pinned,
                "kind": placement.kind,
                "calendar_id": str(placement.calendar_id),
                "google_event_id": placement.google_event_id,
                "gcal_etag": placement.gcal_etag,
                "fingerprint": placement.fingerprint,
                "meta": dict(placement.meta or {}),
            }
            if placement is not None
            else None
        ),
    }


def _register_undo(
    actor: ActorContext,
    session: Session,
    prayer: PrayerInstance,
    placement: Placement | None,
    action: str,
    calendar_action: str = "none",
    provider_event_id: str | None = None,
) -> UndoOut:
    inverse = _snapshot(prayer, placement)
    inverse["calendar_action"] = calendar_action
    inverse["provider_event_id"] = provider_event_id
    return undo.register(
        actor,
        session,
        f"prayer.{action}",
        {"service": "prayers.unpray", "args": inverse},
        "Undo prayer action",
    )


def _event_body(
    prayer: PrayerInstance,
    placement: Placement,
    settings: AppSettings,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    local_day: date | None = None,
) -> EventBody:
    """Build an owned event payload for a prayer placement."""
    tz = ZoneInfo(settings.general.timezone)
    label = prayer.name.capitalize()
    return EventBody(
        summary=f"Qada — {label}" if placement.kind == "qada" else label,
        description=(
            "Scheduled by Tartib · Prayer block\n"
            "Why: prayer time is protected from other scheduled work."
        ),
        start=start or placement.start_at,
        end=end or placement.end_at,
        tz=tz,
        group_key=f"prayer:{(local_day or placement.local_date).isoformat()}:{prayer.name}",
        placement_id=str(placement.id),
        block_kind=placement.kind,
    )


def _event_body_from_snapshot(
    prayer: PrayerInstance,
    placement: dict[str, Any],
    settings: AppSettings,
) -> EventBody:
    """Rebuild an event body from the undo image captured before a prayer action."""
    start = datetime.fromisoformat(placement["start_at"])
    end = datetime.fromisoformat(placement["end_at"])
    local_day = date.fromisoformat(placement["local_date"])
    kind = str(placement["kind"])
    label = prayer.name.capitalize()
    return EventBody(
        summary=f"Qada — {label}" if kind == "qada" else label,
        description=(
            "Scheduled by Tartib · Prayer block\n"
            "Why: prayer time is protected from other scheduled work."
        ),
        start=start,
        end=end,
        tz=ZoneInfo(settings.general.timezone),
        group_key=f"prayer:{local_day.isoformat()}:{prayer.name}",
        placement_id=placement["id"],
        block_kind=kind,
    )


def _write_calendar_op(session: Session, op: Op) -> calendar_writer.Journal:
    """Run a provider write and compensate any completed prefix on failure."""
    port = get_calendar_port(session)
    try:
        return calendar_writer.execute([op], port)
    except ApplyFailed as exc:
        calendar_writer.rollback(exc.journal, port)
        raise PrayerValidationError(
            "CALENDAR_WRITE_FAILED",
            "The calendar could not be updated; no prayer changes were saved.",
            status=502,
        ) from exc


def _calendar_id(session: Session, placement: Placement) -> str:
    calendar = session.get(Calendar, placement.calendar_id)
    if calendar is None or not calendar.enabled or not calendar.writable:
        raise PrayerValidationError(
            "CALENDAR_UNROUTED",
            "The prayer block has no writable calendar.",
            status=422,
        )
    return calendar.google_calendar_id


def prayed(
    actor: ActorContext,
    session: Session,
    prayer_id: UUID,
    at: datetime | None = None,
) -> tuple[PrayerInstance, UndoOut] | None:
    prayer = _load(session, prayer_id)
    if prayer is None:
        return None
    if prayer.state == "prayed":
        raise PrayerValidationError(
            "ALREADY_PRAYED", "This prayer is already marked prayed.", status=409
        )
    instant = at or now()
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise PrayerValidationError("TIMEZONE_REQUIRED", "at must include a timezone.")
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    instant = instant.astimezone(tz)
    if instant > now().astimezone(tz):
        raise PrayerValidationError(
            "FUTURE_PRAYED_AT", "A prayer cannot be marked prayed in the future."
        )
    placement = _placement(session, prayer)
    calendar_action = "none"
    provider_event_id: str | None = None
    written: calendar_writer.Journal | None = None
    new_end: datetime | None = None
    remove_placement = False
    released: list[dict[str, str]] = []
    if placement is not None:
        if instant <= placement.start_at:
            remove_placement = True
            released.append(
                {"start": placement.start_at.isoformat(), "end": placement.end_at.isoformat()}
            )
        else:
            grid = settings.block_rules.slot_granularity_min
            release_at = ceil_to_grid(instant, grid, tz)
            if placement.end_at > release_at:
                new_end = max(placement.start_at + timedelta(minutes=grid), release_at)
                if placement.end_at > new_end:
                    released.append(
                        {"start": new_end.isoformat(), "end": placement.end_at.isoformat()}
                    )
        if placement.google_event_id is not None and (remove_placement or new_end is not None):
            calendar_id = _calendar_id(session, placement)
            before = _event_body(prayer, placement, settings)
            if remove_placement:
                written = _write_calendar_op(
                    session,
                    Op(
                        "delete",
                        placement.id,
                        calendar_id,
                        event_id=placement.google_event_id,
                        before=before,
                    ),
                )
                calendar_action = "delete"
            elif new_end is not None:
                after = _event_body(prayer, placement, settings, end=new_end)
                written = _write_calendar_op(
                    session,
                    Op(
                        "patch",
                        placement.id,
                        calendar_id,
                        event_id=placement.google_event_id,
                        body=after,
                        before=before,
                    ),
                )
                calendar_action = "patch"
            provider_event_id = written.entries[-1].event_id if written is not None else None
    undo_out = _register_undo(
        actor,
        session,
        prayer,
        placement,
        "prayed",
        calendar_action,
        provider_event_id,
    )
    prayer.state = "prayed"
    prayer.prayed_at = instant
    prayer.prayed_by = actor.actor
    if placement is not None:
        if remove_placement:
            placement.status = "removed"
            if calendar_action == "delete":
                placement.google_event_id = None
                placement.gcal_etag = None
                placement.fingerprint = None
        elif new_end is not None:
            placement.end_at = new_end
            placement.gcal_etag = written.entries[-1].etag if written is not None else None
            placement.fingerprint = EventBody.fingerprint_for(placement.start_at, new_end)
    activity.record(actor, session, "prayer", prayer.id, "prayed", f"Marked {prayer.name} prayed")
    jobs.enqueue_replan(session, "prayed", settings.block_rules.replan_debounce_sec, released)
    session.flush()
    return prayer, undo_out


def move_and_pray(
    actor: ActorContext,
    session: Session,
    prayer_id: UUID,
    start: datetime,
) -> tuple[PrayerInstance, UndoOut] | None:
    prayer = _load(session, prayer_id)
    if prayer is None:
        return None
    if prayer.state != "qada":
        raise PrayerValidationError(
            "NOT_QADA", "Only a pending qada prayer can be moved and marked prayed.", status=409
        )
    if start.tzinfo is None or start.utcoffset() is None:
        raise PrayerValidationError("TIMEZONE_REQUIRED", "start must include a timezone.")
    placement = _placement(session, prayer)
    if placement is None:
        raise PrayerValidationError(
            "PLACEMENT_NOT_FOUND", "The qada block has no active placement.", status=409
        )
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    start = start.astimezone(tz)
    if start >= placement.start_at:
        raise PrayerValidationError("MOVE_NOT_EARLIER", "A qada must be moved earlier.")
    if start > now().astimezone(tz):
        raise PrayerValidationError(
            "FUTURE_PRAYER_MOVE", "A qada cannot be moved to a future time."
        )
    calendar_id = _calendar_id(session, placement)
    before = _event_body(prayer, placement, settings)
    after = _event_body(
        prayer,
        placement,
        settings,
        start=start,
        end=start + (placement.end_at - placement.start_at),
        local_day=start.date(),
    )
    if placement.google_event_id is None:
        written = _write_calendar_op(
            session,
            Op("insert", placement.id, calendar_id, body=after),
        )
        calendar_action = "insert"
    else:
        written = _write_calendar_op(
            session,
            Op(
                "patch",
                placement.id,
                calendar_id,
                event_id=placement.google_event_id,
                body=after,
                before=before,
            ),
        )
        calendar_action = "patch"
    provider_event_id = written.entries[-1].event_id
    released = [{"start": placement.start_at.isoformat(), "end": placement.end_at.isoformat()}]
    undo_out = _register_undo(
        actor,
        session,
        prayer,
        placement,
        "move",
        calendar_action,
        provider_event_id,
    )
    duration = placement.end_at - placement.start_at
    placement.start_at = start
    placement.end_at = start + duration
    placement.local_date = start.date()
    placement.owner = "user"
    placement.pinned = True
    placement.google_event_id = provider_event_id
    placement.gcal_etag = written.entries[-1].etag
    placement.fingerprint = EventBody.fingerprint_for(placement.start_at, placement.end_at)
    prayer.state = "prayed"
    prayer.prayed_at = now().astimezone(tz)
    prayer.prayed_by = actor.actor
    activity.record(
        actor, session, "prayer", prayer.id, "moved_prayed", f"Moved and prayed {prayer.name}"
    )
    jobs.enqueue_replan(session, "prayed", settings.block_rules.replan_debounce_sec, released)
    session.flush()
    return prayer, undo_out


def _undo_prayer(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    prayer_data = args.get("prayer")
    placement_data = args.get("placement")
    if not isinstance(prayer_data, dict):
        raise ValueError("prayer undo snapshot is invalid")
    prayer = session.get(PrayerInstance, UUID(prayer_data["id"]))
    if prayer is None:
        raise ValueError("prayer undo target no longer exists")
    settings = get_settings(session)
    calendar_action = args.get("calendar_action", "none")
    provider_event_id = args.get("provider_event_id")
    written: calendar_writer.Journal | None = None
    placement = (
        session.get(Placement, UUID(placement_data["id"]))
        if isinstance(placement_data, dict)
        else None
    )
    if calendar_action != "none":
        if not isinstance(placement_data, dict):
            raise ValueError("prayer calendar undo is missing its placement snapshot")
        before = _event_body_from_snapshot(prayer, placement_data, settings)
        calendar_row = session.get(Calendar, UUID(placement_data["calendar_id"]))
        if calendar_row is None or not calendar_row.enabled or not calendar_row.writable:
            raise PrayerValidationError(
                "CALENDAR_UNROUTED",
                "The prayer block has no writable calendar.",
                status=422,
            )
        if calendar_action == "delete":
            written = _write_calendar_op(
                session,
                Op(
                    "insert",
                    UUID(placement_data["id"]),
                    calendar_row.google_calendar_id,
                    body=before,
                ),
            )
        elif calendar_action == "patch":
            if not isinstance(provider_event_id, str) or placement is None:
                raise ValueError("prayer patch undo is missing its event")
            written = _write_calendar_op(
                session,
                Op(
                    "patch",
                    placement.id,
                    calendar_row.google_calendar_id,
                    event_id=provider_event_id,
                    body=before,
                    before=_event_body(prayer, placement, settings),
                ),
            )
        elif calendar_action == "insert":
            if not isinstance(provider_event_id, str) or placement is None:
                raise ValueError("prayer insert undo is missing its event")
            written = _write_calendar_op(
                session,
                Op(
                    "delete",
                    placement.id,
                    calendar_row.google_calendar_id,
                    event_id=provider_event_id,
                    before=_event_body(prayer, placement, settings),
                ),
            )
        else:
            raise ValueError("prayer calendar undo action is invalid")
    prayer.state = prayer_data["state"]
    prayer.prayed_at = (
        datetime.fromisoformat(prayer_data["prayed_at"]) if prayer_data["prayed_at"] else None
    )
    prayer.prayed_by = prayer_data["prayed_by"]
    if isinstance(placement_data, dict) and placement is not None:
        placement.start_at = datetime.fromisoformat(placement_data["start_at"])
        placement.end_at = datetime.fromisoformat(placement_data["end_at"])
        placement.local_date = date.fromisoformat(placement_data["local_date"])
        placement.status = placement_data["status"]
        placement.owner = placement_data["owner"]
        placement.pinned = placement_data["pinned"]
        placement.google_event_id = placement_data["google_event_id"]
        placement.calendar_id = UUID(placement_data["calendar_id"])
        placement.meta = placement_data["meta"]
        if calendar_action == "delete" and written is not None:
            placement.google_event_id = written.entries[-1].event_id
            placement.gcal_etag = written.entries[-1].etag
            placement.fingerprint = EventBody.fingerprint_for(
                placement.start_at,
                placement.end_at,
            )
        else:
            placement.gcal_etag = placement_data["gcal_etag"]
            placement.fingerprint = placement_data["fingerprint"]
    elif calendar_action != "none":
        raise ValueError("prayer undo placement no longer exists")
    activity.record(
        actor,
        session,
        "prayer",
        prayer.id,
        "prayer_undone",
        "Reverted a prayer action",
    )


undo.register_handler("prayers.unpray", _undo_prayer)
