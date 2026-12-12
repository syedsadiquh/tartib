"""Direct user placement actions (BE-15)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.integrations.google import get_calendar_port
from scheduler.integrations.google.port import CalendarPort, EventBody, GoogleApiError
from scheduler.models import (
    OWNER_ID,
    Activity,
    Calendar,
    ExternalEvent,
    Habit,
    Placement,
    PrayerInstance,
    Task,
)
from scheduler.schemas.habits import HabitLogIn, HabitLogOut
from scheduler.schemas.placements import (
    PlacementActionOut,
    PlacementBlockOut,
    PlacementCreateIn,
    PlacementDetailOut,
)
from scheduler.schemas.tasks import ProgressIn, TaskActionOut
from scheduler.schemas.undo import UndoOut
from scheduler.services import activity, calendar_writer, habits, jobs, tasks, undo
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.calendar_writer import ApplyFailed, Op
from scheduler.services.settings import get_settings


class PlacementError(ValueError):
    """A user placement action could not be validated or written."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _entity(
    session: Session, placement: Placement
) -> tuple[str, str, str | None, str | None, bool, bool]:
    if placement.ref_type == "task":
        task = session.get(Task, placement.ref_id)
        return (
            task.title if task else "Task",
            task.state if task else "task",
            task.effort_key if task else None,
            task.priority_key if task else None,
            bool(task and task.created_by.startswith("agent:")),
            bool(task and task.created_auto_approved),
        )
    if placement.ref_type == "habit":
        habit = session.get(Habit, placement.ref_id)
        return (
            habit.name if habit else "Habit",
            habit.state if habit else "habit",
            None,
            habit.priority_key if habit else None,
            bool(habit and habit.created_by.startswith("agent:")),
            bool(habit and habit.created_auto_approved),
        )
    prayer = session.get(PrayerInstance, placement.ref_id)
    return (
        prayer.name.capitalize() if prayer else "Prayer",
        prayer.state if prayer else "prayer",
        None,
        None,
        False,
        False,
    )


def _block(session: Session, placement: Placement) -> PlacementBlockOut:
    title, state, effort, priority, is_ai, is_auto = _entity(session, placement)
    calendar = session.get(Calendar, placement.calendar_id)
    meta = placement.meta or {}
    return PlacementBlockOut(
        id=placement.id,
        kind=placement.kind,
        title=title,
        start=placement.start_at,
        end=placement.end_at,
        minutes=int((placement.end_at - placement.start_at).total_seconds() // 60),
        ref_type=placement.ref_type,
        ref_id=placement.ref_id,
        calendar_color=calendar.color if calendar is not None else "",
        effort_key=effort,
        priority_key=priority,
        state=state,
        pinned=placement.pinned,
        why=list(meta.get("why", [])),
        rule=meta.get("rule"),
        compressed_from=meta.get("compressed_from"),
        chunk_index=meta.get("chunk_index"),
        chunk_count=meta.get("chunk_count"),
        overflow=bool(meta.get("overflow", False)),
        is_ai=is_ai,
        is_auto=is_auto,
        subtitle=str(meta.get("subtitle", "")),
    )


def _event_body(
    port: CalendarPort, calendar_id: str, placement: Placement, tz: ZoneInfo
) -> EventBody:
    if placement.google_event_id is None:
        raise PlacementError("CALENDAR_EVENT_MISSING", "The placement has no Google event.", 409)
    page = port.list_events(calendar_id, sync_token=None, time_min=None, time_max=None)
    event = next((item for item in page.events if item.id == placement.google_event_id), None)
    if event is None or event.start_at is None or event.end_at is None:
        raise PlacementError("CALENDAR_EVENT_MISSING", "The Google event could not be read.", 409)
    return EventBody(
        summary=event.summary,
        description=event.description,
        start=event.start_at,
        end=event.end_at,
        tz=tz,
        transparency=event.transparency,
        group_key=event.private.get("sch_key", ""),
        placement_id=event.private.get("sch_pid", str(placement.id)),
        block_kind=event.private.get("sch_kind", placement.kind),
        fingerprint=event.private.get("sch_fp", ""),
    )


def _body_data(body: EventBody) -> dict[str, Any]:
    return {
        "summary": body.summary,
        "description": body.description,
        "start": body.start.isoformat(),
        "end": body.end.isoformat(),
        "tz": body.tz.key,
        "transparency": body.transparency,
        "group_key": body.group_key,
        "placement_id": body.placement_id,
        "block_kind": body.block_kind,
        "fingerprint": body.fingerprint,
    }


def _body_from_data(data: dict[str, Any]) -> EventBody:
    return EventBody(
        summary=str(data["summary"]),
        description=str(data["description"]),
        start=datetime.fromisoformat(str(data["start"])),
        end=datetime.fromisoformat(str(data["end"])),
        tz=ZoneInfo(str(data["tz"])),
        transparency=str(data["transparency"]),
        group_key=str(data["group_key"]),
        placement_id=str(data["placement_id"]),
        block_kind=str(data["block_kind"]),
        fingerprint=str(data["fingerprint"]),
    )


def _log_elapsed(
    actor: ActorContext,
    session: Session,
    ref_type: str,
    ref_id: UUID,
    start: datetime,
    minutes: int,
) -> UndoOut | None:
    if minutes <= 0:
        return None
    if ref_type == "task":
        task_result = tasks.progress(actor, session, ref_id, ProgressIn(minutes=minutes))
        result = task_result[1] if task_result is not None else None
    elif ref_type == "habit":
        habit_result = habits.log(
            actor,
            session,
            ref_id,
            HabitLogIn(minutes=minutes, date=start.date()),
        )
        result = habit_result[2] if habit_result is not None else None
    else:
        return None
    meeting = session.scalar(
        select(ExternalEvent.summary)
        .join(Calendar, Calendar.id == ExternalEvent.calendar_id)
        .where(
            Calendar.enabled.is_(True),
            Calendar.treat_as_busy.is_(True),
            ExternalEvent.cancelled.is_(False),
            ExternalEvent.transparency == "opaque",
            ExternalEvent.response_status.is_distinct_from("declined"),
            ExternalEvent.start_at < start + timedelta(minutes=minutes),
            ExternalEvent.end_at > start,
        )
        .order_by(ExternalEvent.start_at, ExternalEvent.id)
        .limit(1)
    )
    if meeting:
        activity.record(
            actor,
            session,
            ref_type,
            ref_id,
            "placement.over_meeting",
            f"Worked during {meeting}",
            {"meeting": meeting},
        )
    return result


def _write(session: Session, operation: Op, port: CalendarPort) -> calendar_writer.Journal:
    try:
        return calendar_writer.execute([operation], port)
    except ApplyFailed as exc:
        result = calendar_writer.rollback(exc.journal, port)
        if result.errors:
            raise PlacementError(
                "CALENDAR_WRITE_FAILED", "Calendar write and rollback failed.", 502
            ) from exc
        raise PlacementError(
            "CALENDAR_WRITE_FAILED", "Calendar write failed; it was rolled back.", 502
        ) from exc
    except GoogleApiError as exc:
        raise PlacementError("CALENDAR_WRITE_FAILED", "Calendar is unavailable.", 502) from exc


def detail(session: Session, placement_id: UUID) -> PlacementDetailOut | None:
    placement = session.scalar(
        select(Placement).where(
            Placement.id == placement_id,
            Placement.user_id == OWNER_ID,
            Placement.status == "active",
        )
    )
    if placement is None:
        return None
    history = session.scalars(
        select(Activity)
        .where(
            Activity.user_id == OWNER_ID,
            Activity.entity_type == placement.ref_type,
            Activity.entity_id == placement.ref_id,
        )
        .order_by(Activity.ts.desc(), Activity.id.desc())
        .limit(50)
    ).all()
    return PlacementDetailOut(
        block=_block(session, placement),
        history=[
            {
                "ts": item.ts.isoformat(),
                "kind": item.kind,
                "summary": item.summary,
                "actor": item.actor,
            }
            for item in history
        ],
        actions=["move", "unpin", "progress"],
    )


def move(
    actor: ActorContext,
    session: Session,
    placement_id: UUID,
    start: datetime,
    end: datetime | None,
) -> PlacementActionOut | None:
    placement = session.scalar(
        select(Placement)
        .where(
            Placement.id == placement_id,
            Placement.user_id == OWNER_ID,
            Placement.status == "active",
        )
        .with_for_update()
    )
    if placement is None:
        return None
    if start.tzinfo is None or start.utcoffset() is None:
        raise PlacementError("TIMEZONE_REQUIRED", "start must include a timezone offset.")
    duration = placement.end_at - placement.start_at
    new_start = start
    new_end = end or (new_start + duration)
    if new_end.tzinfo is None or new_end.utcoffset() is None or new_end <= new_start:
        raise PlacementError("INVALID_INTERVAL", "The new placement interval is invalid.")
    if placement.kind in {"prayer", "qada"}:
        raise PlacementError(
            "PRAYER_IMMOVABLE", "Prayer and qada placements use prayer actions.", 409
        )
    conflict = session.scalar(
        select(Placement.id)
        .where(
            Placement.status == "active",
            Placement.kind.in_(["prayer", "qada"]),
            Placement.id != placement.id,
            Placement.start_at < new_end,
            Placement.end_at > new_start,
        )
        .limit(1)
    )
    if conflict is not None:
        raise PlacementError("OVERLAPS_PRAYER", "The block cannot overlap a prayer or qada.")
    calendar = session.get(Calendar, placement.calendar_id)
    if calendar is None or not calendar.enabled or not calendar.writable:
        raise PlacementError("CALENDAR_UNROUTED", "The placement calendar is not writable.")
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    port = get_calendar_port(session)
    before = _event_body(port, calendar.google_calendar_id, placement, tz)
    current = now().astimezone(tz)
    elapsed_min = (
        max(0, int((min(new_end, current) - new_start).total_seconds() // 60))
        if new_start < current
        else 0
    )
    progress_undo = _log_elapsed(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        new_start.astimezone(tz),
        elapsed_min,
    )
    removes_future = False
    actual_start = current if new_start < current < new_end else new_start
    after = replace(
        before,
        start=actual_start,
        end=new_end,
        fingerprint=EventBody.fingerprint_for(actual_start, new_end),
    )
    journal = _write(
        session,
        Op(
            "patch",
            placement.id,
            calendar.google_calendar_id,
            placement.google_event_id,
            body=after,
            before=before,
        ),
        port,
    )
    old = {
        "start": placement.start_at.isoformat(),
        "end": placement.end_at.isoformat(),
        "local_date": placement.local_date.isoformat(),
        "owner": placement.owner,
        "pinned": placement.pinned,
        "etag": placement.gcal_etag,
        "fingerprint": placement.fingerprint,
        "status": placement.status,
        "google_event_id": placement.google_event_id,
        "before": _body_data(before),
        "event_removed": removes_future,
    }
    placement.start_at, placement.end_at = actual_start, new_end
    placement.local_date = actual_start.astimezone(tz).date()
    placement.owner, placement.pinned = "user", True
    placement.status = "active"
    placement.gcal_etag = journal.entries[-1].etag
    placement.fingerprint = EventBody.fingerprint_for(actual_start, new_end)
    stamp(actor, placement)
    title, _state, _effort, _priority, _is_ai, _is_auto = _entity(session, placement)
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "placement.pinned",
        f"You pinned {title}",
        {"placement_id": str(placement.id), "start": actual_start.isoformat()},
    )
    jobs.enqueue_replan(session, "placement_move", settings.block_rules.replan_debounce_sec)
    undo_out = undo.register(
        actor,
        session,
        "placement.move",
        {
            "service": "placements.unmove",
            "args": {
                "placement_id": str(placement.id),
                "old": old,
                "calendar_id": str(placement.calendar_id),
                "progress_token": progress_undo.token if progress_undo else None,
            },
        },
        "Restore previous placement",
    )
    return PlacementActionOut(block=_block(session, placement), undo=undo_out)


def unpin(actor: ActorContext, session: Session, placement_id: UUID) -> PlacementActionOut | None:
    placement = session.scalar(
        select(Placement)
        .where(Placement.id == placement_id, Placement.status == "active")
        .with_for_update()
    )
    if placement is None:
        return None
    old = {"owner": placement.owner, "pinned": placement.pinned}
    placement.owner, placement.pinned = "engine", False
    stamp(actor, placement)
    settings = get_settings(session)
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "placement.unpinned",
        "Unpinned block",
        {"placement_id": str(placement.id)},
    )
    jobs.enqueue_replan(session, "placement_unpin", settings.block_rules.replan_debounce_sec)
    undo_out = undo.register(
        actor,
        session,
        "placement.unpin",
        {"service": "placements.repin", "args": {"placement_id": str(placement.id), **old}},
        "Restore pin",
    )
    return PlacementActionOut(block=_block(session, placement), undo=undo_out)


def create(actor: ActorContext, session: Session, payload: PlacementCreateIn) -> PlacementActionOut:
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    start, end = payload.start.astimezone(tz), payload.end.astimezone(tz)
    if end <= start:
        raise PlacementError("INVALID_INTERVAL", "end must be later than start.")
    current = now().astimezone(tz)
    prayer_overlap = session.scalar(
        select(Placement.id)
        .where(
            Placement.status == "active",
            Placement.kind.in_(["prayer", "qada"]),
            Placement.start_at < end,
            Placement.end_at > start,
        )
        .limit(1)
    )
    if prayer_overlap is not None:
        raise PlacementError("OVERLAPS_PRAYER", "A user block cannot overlap a prayer or qada.")
    entity: Task | Habit | None
    if payload.task_id is not None:
        entity = session.scalar(
            select(Task).where(Task.id == payload.task_id, Task.user_id == OWNER_ID)
        )
        ref_type, kind = "task", "task_chunk"
        calendar_id = entity.calendar_id if entity is not None else None
        title = entity.title if entity is not None else ""
    else:
        entity = session.scalar(
            select(Habit).where(Habit.id == payload.habit_id, Habit.user_id == OWNER_ID)
        )
        ref_type, kind = "habit", "habit"
        calendar_id = entity.calendar_id if entity is not None else None
        title = entity.name if entity is not None else ""
    if entity is None:
        raise PlacementError("SUBJECT_NOT_FOUND", "The task or habit does not exist.", 404)
    if calendar_id is None:
        raise PlacementError(
            "CALENDAR_UNROUTED", "Choose a writable calendar before creating a block."
        )
    calendar = session.get(Calendar, calendar_id)
    if calendar is None or not calendar.enabled or not calendar.writable:
        raise PlacementError(
            "CALENDAR_UNROUTED", "Choose a writable calendar before creating a block."
        )
    elapsed_end = min(end, current)
    elapsed_min = max(0, int((elapsed_end - start).total_seconds() // 60)) if start < current else 0
    progress_undo = _log_elapsed(actor, session, ref_type, entity.id, start, elapsed_min)
    actual_start = current if start < current < end else start
    placement = Placement(
        id=uuid4(),
        user_id=OWNER_ID,
        ref_type=ref_type,
        ref_id=entity.id,
        kind=kind,
        local_date=actual_start.date(),
        start_at=actual_start,
        end_at=end,
        calendar_id=calendar.id,
        owner="user",
        pinned=True,
        meta={"why": ["created by user"]},
    )
    stamp(actor, placement, created=True)
    port = get_calendar_port(session)
    body = EventBody(
        summary=title,
        description=(
            f"Scheduled by Tartib · {kind.replace('_', ' ').capitalize()}\nWhy: created by user"
        ),
        start=actual_start,
        end=end,
        tz=tz,
        group_key=f"user:{ref_type}:{entity.id}",
        placement_id=str(placement.id),
        block_kind=kind,
    )
    journal = _write(
        session, Op("insert", placement.id, calendar.google_calendar_id, body=body), port
    )
    placement.google_event_id = journal.entries[-1].event_id
    placement.gcal_etag = journal.entries[-1].etag
    placement.fingerprint = EventBody.fingerprint_for(actual_start, end)
    session.add(placement)
    session.flush()
    activity.record(
        actor,
        session,
        ref_type,
        entity.id,
        "placement.created",
        f"Created block for {title}",
        {"placement_id": str(placement.id)},
    )
    jobs.enqueue_replan(session, "placement_create", settings.block_rules.replan_debounce_sec)
    undo_out = undo.register(
        actor,
        session,
        "placement.create",
        {
            "service": "placements.remove_created",
            "args": {
                "placement_id": str(placement.id),
                "progress_token": progress_undo.token if progress_undo else None,
            },
        },
        "Remove created block",
    )
    return PlacementActionOut(block=_block(session, placement), undo=undo_out)


def progress(
    actor: ActorContext, session: Session, placement_id: UUID, minutes: int
) -> TaskActionOut | HabitLogOut | None:
    placement = session.scalar(
        select(Placement).where(Placement.id == placement_id, Placement.status == "active")
    )
    if placement is None:
        return None
    if placement.ref_type == "task":
        task_result = tasks.progress(actor, session, placement.ref_id, ProgressIn(minutes=minutes))
        if task_result is None:
            return None
        return TaskActionOut(task=task_result[0], undo=task_result[1])
    elif placement.ref_type == "habit":
        habit_result = habits.log(
            actor,
            session,
            placement.ref_id,
            HabitLogIn(minutes=minutes, date=placement.local_date),
        )
        if habit_result is None:
            return None
        return HabitLogOut(habit=habit_result[0], occurrence=habit_result[1], undo=habit_result[2])
    else:
        raise PlacementError("PROGRESS_UNSUPPORTED", "Prayer blocks use the prayer action.", 409)


def _undo_move(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    placement = session.get(Placement, UUID(args["placement_id"]))
    if placement is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The placement no longer exists.", 409)
    progress_token = args.get("progress_token")
    if isinstance(progress_token, str):
        undo.apply(actor, session, progress_token)
    old = args["old"]
    placement.start_at = datetime.fromisoformat(old["start"])
    placement.end_at = datetime.fromisoformat(old["end"])
    placement.local_date = date.fromisoformat(old["local_date"])
    placement.owner, placement.pinned = old["owner"], bool(old["pinned"])
    placement.gcal_etag, placement.fingerprint = old["etag"], old["fingerprint"]
    placement.status = old["status"]
    placement.google_event_id = old["google_event_id"]
    stamp(actor, placement)
    calendar = session.get(Calendar, placement.calendar_id)
    if calendar is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The Google event cannot be restored.", 409)
    settings = get_settings(session)
    port = get_calendar_port(session)
    before = _body_from_data(old["before"])
    if old["event_removed"]:
        journal = _write(
            session,
            Op("insert", placement.id, calendar.google_calendar_id, body=before),
            port,
        )
        placement.google_event_id = journal.entries[-1].event_id
    else:
        if placement.google_event_id is None:
            raise undo.UndoError("UNDO_UNAVAILABLE", "The Google event cannot be restored.", 409)
        current = _event_body(
            port, calendar.google_calendar_id, placement, ZoneInfo(settings.general.timezone)
        )
        journal = _write(
            session,
            Op(
                "patch",
                placement.id,
                calendar.google_calendar_id,
                placement.google_event_id,
                body=before,
                before=current,
            ),
            port,
        )
    placement.gcal_etag = journal.entries[-1].etag
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "placement.move_undone",
        "Restored previous placement",
        {"placement_id": str(placement.id)},
    )


def _undo_unpin(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    placement = session.get(Placement, UUID(args["placement_id"]))
    if placement is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The placement no longer exists.", 409)
    placement.owner, placement.pinned = str(args["owner"]), bool(args["pinned"])
    stamp(actor, placement)
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "placement.unpin_undone",
        "Restored pin",
        {"placement_id": str(placement.id)},
    )


def _undo_created(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    placement = session.get(Placement, UUID(args["placement_id"]))
    if placement is None or placement.status != "active":
        raise undo.UndoError("UNDO_UNAVAILABLE", "The created block no longer exists.", 409)
    progress_token = args.get("progress_token")
    if isinstance(progress_token, str):
        undo.apply(actor, session, progress_token)
    calendar = session.get(Calendar, placement.calendar_id)
    if calendar is None or placement.google_event_id is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The created event cannot be removed.", 409)
    port = get_calendar_port(session)
    before = _event_body(
        port,
        calendar.google_calendar_id,
        placement,
        ZoneInfo(get_settings(session).general.timezone),
    )
    _write(
        session,
        Op(
            "delete",
            placement.id,
            calendar.google_calendar_id,
            placement.google_event_id,
            before=before,
        ),
        port,
    )
    placement.status = "removed"
    stamp(actor, placement)
    activity.record(
        actor,
        session,
        placement.ref_type,
        placement.ref_id,
        "placement.create_undone",
        "Removed created block",
        {"placement_id": str(placement.id)},
    )


undo.register_handler("placements.unmove", _undo_move)
undo.register_handler("placements.repin", _undo_unpin)
undo.register_handler("placements.remove_created", _undo_created)
