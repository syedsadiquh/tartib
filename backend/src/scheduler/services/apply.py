"""Apply an accepted plan to Google Calendar, then persist its database projection."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine import Change, Interval, RuleCode, category_of
from scheduler.engine.timeutil import local_date
from scheduler.integrations.google import get_calendar_port
from scheduler.integrations.google.port import EventBody, GoogleApiError
from scheduler.models import (
    OWNER_ID,
    Activity,
    Calendar,
    EngineLog,
    HabitOccurrence,
    Placement,
    PlanRun,
    PrayerInstance,
    Task,
)
from scheduler.schemas.plan import PlanRunOut
from scheduler.services import calendar_writer, planning
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.calendar_writer import ApplyFailed, Op
from scheduler.services.settings import get_settings

logger = logging.getLogger(__name__)


class ApplyError(ValueError):
    """An invalid or stale plan apply request."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _body(
    change: dict[str, Any], placement_id: UUID, start: datetime, end: datetime, tz: ZoneInfo
) -> EventBody:
    kind = change["block_kind"]
    return EventBody(
        summary=change["title"],
        description=f"Scheduled by Tartib · {kind.replace('_', ' ').capitalize()}\n"
        + "Why: "
        + str(change.get("reason") or "planned by Tartib"),
        start=start,
        end=end,
        tz=tz,
        group_key=str(change["group_key"]),
        placement_id=str(placement_id),
        block_kind=kind,
    )


def _interval(
    change: dict[str, Any], override: dict[str, datetime] | None
) -> tuple[datetime, datetime] | None:
    if override is not None:
        return override["start"], override["end"]
    interval = change.get("to_interval")
    if interval is None:
        return None
    return datetime.fromisoformat(str(interval["start"])), datetime.fromisoformat(
        str(interval["end"])
    )


def _resolve_calendar(session: Session, change: dict[str, Any]) -> Calendar:
    parsed = Change(
        id=change["id"],
        kind=change["kind"],
        group_key=change["group_key"],
        ref_type=change["ref_type"],
        ref_id=UUID(change["ref_id"]),
        placement_id=UUID(change["placement_id"]) if change.get("placement_id") else None,
        block_kind=change["block_kind"],
        title=change["title"],
        from_interval=Interval(
            datetime.fromisoformat(change["from_interval"]["start"]),
            datetime.fromisoformat(change["from_interval"]["end"]),
        )
        if change.get("from_interval")
        else None,
        to_interval=Interval(
            datetime.fromisoformat(change["to_interval"]["start"]),
            datetime.fromisoformat(change["to_interval"]["end"]),
        )
        if change.get("to_interval")
        else None,
        cross_day=change["cross_day"],
        delta_min=change["delta_min"],
        rule=RuleCode(change["rule"]),
        reason=change["reason"],
        why=tuple(change["why"]),
        classification=change["classification"],
        requires=tuple(change["requires"]),
        meta=change.get("meta", {}),
    )
    calendar = planning._calendar_for(session, get_settings(session), parsed)
    if calendar is None or not calendar.enabled or not calendar.writable:
        raise ApplyError(
            "CALENDAR_UNROUTED", "An accepted change no longer has a writable calendar.", 422
        )
    return calendar


def _check_override(
    session: Session, change: dict[str, Any], start: datetime, end: datetime
) -> None:
    settings = get_settings(session)
    if (
        start.tzinfo is None
        or start.utcoffset() is None
        or end.tzinfo is None
        or end.utcoffset() is None
    ):
        raise ApplyError("OVERRIDE_INVALID", "Override timestamps must include a timezone.", 422)
    local_start = start.astimezone(ZoneInfo(settings.general.timezone))
    minute_of_day = local_start.hour * 60 + local_start.minute
    grid = settings.block_rules.slot_granularity_min
    if start.second or start.microsecond or minute_of_day % grid or end <= start:
        raise ApplyError(
            "OVERRIDE_INVALID",
            "The override must be positive and start on the scheduling grid.",
            422,
        )
    if change["ref_type"] not in {"task", "habit"}:
        raise ApplyError("OVERRIDE_INVALID", "Only task and habit blocks can be dragged.", 422)
    for placement in session.scalars(
        select(Placement).where(Placement.status == "active", Placement.pinned.is_(True))
    ).all():
        if start < placement.end_at and placement.start_at < end:
            raise ApplyError("OVERRIDE_INVALID", "The override overlaps a pinned block.", 422)
    from scheduler.models import ExternalEvent

    obstacle = session.scalar(
        select(ExternalEvent.id)
        .join(Calendar, Calendar.id == ExternalEvent.calendar_id)
        .where(
            Calendar.treat_as_busy.is_(True),
            Calendar.enabled.is_(True),
            ExternalEvent.cancelled.is_(False),
            ExternalEvent.transparency == "opaque",
            ExternalEvent.response_status.is_distinct_from("declined"),
            ExternalEvent.start_at < end,
            ExternalEvent.end_at > start,
        )
        .limit(1)
    )
    if (
        obstacle is not None
        or session.scalar(
            select(Placement.id)
            .where(
                Placement.status == "active",
                Placement.kind.in_(["prayer", "qada"]),
                Placement.start_at < end,
                Placement.end_at > start,
            )
            .limit(1)
        )
        is not None
    ):
        raise ApplyError(
            "OVERRIDE_INVALID", "The override overlaps a meeting, prayer or qada.", 422
        )


def _ordered(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rank = {"delete": 0, "move": 1, "resize": 1, "create": 2}
    return sorted(changes, key=lambda item: (rank[item["kind"]], item["id"]))


def _before_event(port: Any, calendar_id: str, event_id: str, tz: ZoneInfo) -> EventBody:
    """Read the exact current body so rollback can restore its user-visible fields."""
    page = port.list_events(calendar_id, sync_token=None, time_min=None, time_max=None)
    event = next((item for item in page.events if item.id == event_id), None)
    if event is None or event.start_at is None or event.end_at is None:
        raise ApplyError("CALENDAR_EVENT_MISSING", "The current app event could not be read.", 409)
    return EventBody(
        summary=event.summary,
        description=event.description,
        start=event.start_at,
        end=event.end_at,
        tz=tz,
        transparency=event.transparency,
        group_key=event.private.get("sch_key", ""),
        placement_id=event.private.get("sch_pid", ""),
        block_kind=event.private.get("sch_kind", ""),
        fingerprint=event.private.get("sch_fp", ""),
    )


def _record_failed_apply(
    session: Session,
    run_id: UUID,
    actor: ActorContext,
    error: str,
    rollback: calendar_writer.RollbackResult,
    port: Any,
) -> None:
    """Persist the failed run and alert after the request transaction is rolled back."""
    bind = session.get_bind()
    session.rollback()
    with Session(bind=bind) as repair_session, repair_session.begin():
        run = repair_session.scalar(
            select(PlanRun)
            .where(PlanRun.id == run_id, PlanRun.user_id == OWNER_ID)
            .with_for_update()
        )
        if run is None:
            return
        for placement_id, event_id in rollback.restored_event_ids.items():
            placement = repair_session.get(Placement, placement_id)
            if placement is None:
                continue
            calendar = repair_session.get(Calendar, placement.calendar_id)
            if calendar is None:
                continue
            page = port.list_events(
                calendar.google_calendar_id,
                sync_token=None,
                time_min=None,
                time_max=None,
            )
            event = next((item for item in page.events if item.id == event_id), None)
            placement.google_event_id = event_id
            placement.gcal_etag = event.etag if event is not None else None
        run.status = "failed"
        run.error = "CALENDAR_WRITE_FAILED"
        repair_session.add(
            EngineLog(
                user_id=OWNER_ID,
                plan_run_id=run.id,
                rule="APPLY_ROLLED_BACK",
                category="apply",
                title="Plan apply failed",
                detail=error,
                effect={"rollback_errors": list(rollback.errors)},
                actor=actor.actor,
                auto_approved=actor.auto_approved,
            )
        )
        # No notification is enqueued for this failure: the dispatcher owns that kind and
        # does not exist yet (WK-04/IN-10, D-93). The EngineLog row above is the record.


def _repair_restored_ids(session: Session, restored_event_ids: dict[UUID, str], port: Any) -> None:
    """Keep placement references in sync when rollback had to recreate a deleted event."""
    if not restored_event_ids:
        return
    bind = session.get_bind()
    session.rollback()
    with Session(bind=bind) as repair_session, repair_session.begin():
        for placement_id, event_id in restored_event_ids.items():
            placement = repair_session.get(Placement, placement_id)
            if placement is None:
                continue
            calendar = repair_session.get(Calendar, placement.calendar_id)
            if calendar is None:
                continue
            page = port.list_events(
                calendar.google_calendar_id,
                sync_token=None,
                time_min=None,
                time_max=None,
            )
            event = next((item for item in page.events if item.id == event_id), None)
            placement.google_event_id = event_id
            placement.gcal_etag = event.etag if event is not None else None


def apply(
    actor: ActorContext,
    session: Session,
    plan_run_id: UUID,
    accept: list[str],
    *,
    overrides: dict[str, dict[str, datetime]] | None = None,
    confirm: bool,
) -> PlanRunOut:
    """Apply selected changes; provider writes precede one atomic DB projection."""
    if not confirm:
        raise ApplyError("CONFIRM_REQUIRED", "Applying a plan requires explicit confirmation.", 422)
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("plan"))))
    run = session.scalar(
        select(PlanRun)
        .where(PlanRun.id == plan_run_id, PlanRun.user_id == OWNER_ID)
        .with_for_update()
    )
    if run is None:
        raise ApplyError("PLAN_NOT_FOUND", "The plan run does not exist.", 404)
    if run.status != "proposed":
        raise ApplyError("PLAN_STALE", "The plan is no longer proposed; fetch the current plan.")
    by_id = {item["id"]: item for item in run.changes or []}
    selected = set(accept)
    if (
        not selected
        or not selected <= by_id.keys()
        or (overrides and not set(overrides) <= selected)
    ):
        raise ApplyError(
            "PLAN_CHANGE_INVALID",
            "Choose existing changes and override only accepted changes.",
            422,
        )
    missing = sorted(
        {
            required
            for key in selected
            for required in by_id[key].get("requires", [])
            if required not in selected
        }
    )
    if missing:
        raise ApplyError("CONFLICT_REQUIRES", "Accepted changes require additional changes.", 409)
    chosen = _ordered([by_id[key] for key in selected])
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    port = get_calendar_port(session)
    ops: list[Op] = []
    plans: list[dict[str, Any]] = []
    try:
        for change in chosen:
            calendar = _resolve_calendar(session, change)
            placement = (
                session.get(Placement, UUID(change["placement_id"]))
                if change.get("placement_id")
                else None
            )
            target = _interval(change, (overrides or {}).get(change["id"]))
            if change["id"] in (overrides or {}):
                assert target is not None
                _check_override(session, change, *target)
            placement_id = placement.id if placement is not None else uuid4()
            if change["kind"] == "delete":
                if placement is not None and placement.google_event_id:
                    old_calendar = session.get(Calendar, placement.calendar_id)
                    if old_calendar is None:
                        raise ApplyError(
                            "CALENDAR_UNROUTED", "The source calendar no longer exists.", 422
                        )
                    ops.append(
                        Op(
                            "delete",
                            placement.id,
                            old_calendar.google_calendar_id,
                            placement.google_event_id,
                            before=_before_event(
                                port, old_calendar.google_calendar_id, placement.google_event_id, tz
                            ),
                        )
                    )
                plans.append(
                    {
                        "change": change,
                        "placement": placement,
                        "calendar": calendar,
                        "placement_id": placement_id,
                        "target": None,
                    }
                )
                continue
            if target is None:
                raise ApplyError(
                    "PLAN_CHANGE_INVALID",
                    "A non-delete change is missing its target interval.",
                    422,
                )
            start, end = target
            body = _body(change, placement_id, start, end, tz)
            if placement is None:
                ops.append(Op("insert", placement_id, calendar.google_calendar_id, body=body))
            elif placement.google_event_id is None:
                ops.append(Op("insert", placement.id, calendar.google_calendar_id, body=body))
            else:
                old_calendar = session.get(Calendar, placement.calendar_id)
                if old_calendar is None:
                    raise ApplyError(
                        "CALENDAR_UNROUTED", "The source calendar no longer exists.", 422
                    )
                if old_calendar.id != calendar.id:
                    ops.append(
                        Op(
                            "move",
                            placement.id,
                            old_calendar.google_calendar_id,
                            placement.google_event_id,
                            destination_calendar_id=calendar.google_calendar_id,
                        )
                    )
                    ops.append(
                        Op(
                            "patch",
                            placement.id,
                            calendar.google_calendar_id,
                            placement.google_event_id,
                            body=body,
                            before=_before_event(
                                port, old_calendar.google_calendar_id, placement.google_event_id, tz
                            ),
                        )
                    )
                else:
                    ops.append(
                        Op(
                            "patch",
                            placement.id,
                            calendar.google_calendar_id,
                            placement.google_event_id,
                            body=body,
                            before=_before_event(
                                port, old_calendar.google_calendar_id, placement.google_event_id, tz
                            ),
                        )
                    )
            plans.append(
                {
                    "change": change,
                    "placement": placement,
                    "calendar": calendar,
                    "placement_id": placement_id,
                    "target": target,
                }
            )
        _assert_no_overlap(session, plans)
        journal = calendar_writer.execute(ops, port)
    except ApplyFailed as exc:
        result = calendar_writer.rollback(exc.journal, port)
        _record_failed_apply(session, run.id, actor, str(exc), result, port)
        raise ApplyError(
            "CALENDAR_WRITE_FAILED",
            "Calendar update failed; completed changes were rolled back.",
            502,
        ) from exc
    except GoogleApiError as exc:
        raise ApplyError(
            "CALENDAR_WRITE_FAILED", "Calendar update failed before changes were applied.", 502
        ) from exc

    refs: dict[UUID, Any] = {}
    for entry in journal.entries:
        refs[entry.placement_id] = entry
    for item in plans:
        change, placement = item["change"], item["placement"]
        if change["kind"] == "delete":
            if placement is not None:
                placement.status = "removed"
                stamp(actor, placement)
        else:
            next_entry = refs.get(item["placement_id"])
            if item["target"] is None:
                continue
            start, end = item["target"]
            if placement is None:
                placement = Placement(
                    user_id=OWNER_ID,
                    id=item["placement_id"],
                    ref_type=change["ref_type"],
                    ref_id=UUID(change["ref_id"]),
                    kind=change["block_kind"],
                    local_date=local_date(start, tz),
                    start_at=start,
                    end_at=end,
                    calendar_id=item["calendar"].id,
                    owner="engine",
                    pinned=False,
                    created_plan_run_id=run.id,
                    updated_plan_run_id=run.id,
                    meta=change.get("meta", {}),
                )
                stamp(actor, placement, created=True)
                session.add(placement)
            else:
                placement.start_at, placement.end_at = start, end
                placement.local_date = local_date(start, tz)
                placement.calendar_id = item["calendar"].id
                placement.updated_plan_run_id = run.id
                stamp(actor, placement)
            if next_entry is not None:
                placement.google_event_id = next_entry.event_id
                placement.gcal_etag = next_entry.etag
                placement.fingerprint = EventBody.fingerprint_for(start, end)
            if item["change"]["id"] in (overrides or {}):
                placement.owner = "user"
                placement.pinned = True
        if change["ref_type"] == "task":
            task = session.get(Task, UUID(change["ref_id"]))
            if task is not None and task.state == "inbox":
                task.state = "scheduled"
                stamp(actor, task)
            elif task is not None and change["kind"] == "delete" and task.state == "scheduled":
                with session.no_autoflush:
                    active_placement = session.scalar(
                        select(Placement.id).where(
                            Placement.ref_type == "task",
                            Placement.ref_id == task.id,
                            Placement.status == "active",
                        )
                    )
                if active_placement is None:
                    task.state = "inbox"
                    stamp(actor, task)
        if change["ref_type"] == "habit":
            occurrence = session.get(HabitOccurrence, UUID(change["ref_id"]))
            if occurrence is not None:
                occurrence.planned_min = (
                    int((item["target"][1] - item["target"][0]).total_seconds() // 60)
                    if item["target"]
                    else 0
                )
                base_min = int(
                    change.get("meta", {}).get("compressed_from", occurrence.planned_min or 0)
                )
                occurrence.compressed_min = max(0, base_min - (occurrence.planned_min or 0))
        if change["ref_type"] == "prayer":
            prayer = session.get(PrayerInstance, UUID(change["ref_id"]))
            if prayer is not None and change["kind"] != "delete":
                if change["block_kind"] == "qada":
                    prayer.state = "qada"
                    prayer.qada_index = change.get("meta", {}).get("qada_index")
                else:
                    prayer.state = "normal" if item["target"][0] == prayer.anchor_at else "shifted"
        session.add(
            Activity(
                user_id=OWNER_ID,
                entity_type=change["ref_type"],
                entity_id=UUID(change["ref_id"]),
                kind="plan.apply",
                summary=change["reason"],
                data={"change_id": change["id"]},
                actor=actor.actor,
                auto_approved=actor.auto_approved,
            )
        )
        session.add(
            EngineLog(
                user_id=OWNER_ID,
                plan_run_id=run.id,
                rule=change["rule"],
                category=category_of(RuleCode(change["rule"])).value,
                subject_type=change["ref_type"],
                subject_id=UUID(change["ref_id"]),
                title=change["title"],
                detail=change["reason"],
                effect={"change_id": change["id"], "kind": change["kind"]},
                actor=actor.actor,
                auto_approved=actor.auto_approved,
            )
        )
    applied = sorted(set(run.accepted_change_ids or []) | selected)
    run.accepted_change_ids = applied
    run.auto_applied = actor.auto_approved
    run.decided_by = actor.actor
    run.decided_auto_approved = actor.auto_approved
    remaining = [item for item in run.changes or [] if item["id"] not in selected]
    run.changes = remaining
    run.status = "proposed" if remaining else "applied"
    run.summary = {
        **{
            kind: sum(change["kind"] == kind for change in remaining)
            for kind in ("create", "move", "resize", "delete")
        },
        "safe": sum(change["classification"] == "safe" for change in remaining),
        "ask": sum(change["classification"] == "ask" for change in remaining),
        "flags": len(run.flags or []),
    }
    if not remaining:
        run.applied_at = now()
    try:
        # The savepoint keeps the session usable if a constraint still fires here, so the
        # compensation below can write (an aborted transaction would refuse the rollback).
        with session.begin_nested():
            session.flush()
    except IntegrityError as exc:
        rollback_result = calendar_writer.rollback(journal, port)
        _repair_restored_ids(session, rollback_result.restored_event_ids, port)
        raise ApplyError(
            "APPLY_CONFLICT", "The plan conflicts with an active placement.", 409
        ) from exc
    # The Notion mirror (IN-08) is not built yet; its job kind has no handler, so enqueueing
    # it here would only produce a failing row per apply (D-93).
    return planning.to_out(run)


def _assert_no_overlap(session: Session, plans: list[dict[str, Any]]) -> None:
    """Refuse a change set that would claim an interval another placement holds.

    The ``placement_no_overlap`` exclusion constraint is ``DEFERRABLE INITIALLY DEFERRED``, so a
    collision is only reported at COMMIT — in the request middleware, outside this function's
    handler — and the request died as a 500 after Google had already been written to. Checking
    before the provider call turns it into the documented 409 and leaves the calendar untouched
    (D-95). Rows this same change set deletes are not a conflict: the deferred check sees them as
    removed by the time it runs.
    """
    wanted: list[tuple[UUID, datetime, datetime, UUID]] = []
    removing: set[UUID] = set()
    for item in plans:
        if item["change"]["kind"] == "delete":
            removing.add(item["placement_id"])
            continue
        if item["target"] is None:
            continue
        start, end = item["target"]
        wanted.append((item["calendar"].id, start, end, item["placement_id"]))
    if not wanted:
        return
    # A change this set removes frees its interval in the same transaction (the exclusion
    # constraint is deferred), so its row is not a conflict; a re-applied create is.
    touched = {placement_id for _calendar, _start, _end, placement_id in wanted} | removing
    window_start = min(start for _calendar, start, _end, _pid in wanted)
    window_end = max(end for _calendar, _start, end, _pid in wanted)
    existing = session.scalars(
        select(Placement).where(
            Placement.calendar_id.in_({calendar for calendar, _s, _e, _p in wanted}),
            Placement.status == "active",
            Placement.start_at < window_end,
            Placement.end_at > window_start,
        )
    ).all()
    conflict = ApplyError("APPLY_CONFLICT", "The plan conflicts with an active placement.", 409)
    for row in existing:
        if row.id in touched:
            continue
        for calendar_id, start, end, _pid in wanted:
            if row.calendar_id == calendar_id and row.start_at < end and start < row.end_at:
                raise conflict
    ordered = sorted(wanted, key=lambda item: (item[0], item[1], item[3].hex))
    for first, second in zip(ordered, ordered[1:], strict=False):
        if first[0] == second[0] and second[1] < first[2] and first[1] < second[2]:
            raise conflict


def auto_apply(session: Session, plan_run_id: UUID) -> PlanRunOut | None:
    """Apply only currently safe changes whose dependency closure is also safe."""
    run = session.get(PlanRun, plan_run_id)
    if run is None or run.status != "proposed":
        return None
    settings = get_settings(session)
    if not settings.block_rules.auto_apply_safe:
        return None
    eligible = {
        change["id"]
        for change in run.changes or []
        if change["classification"] == "safe"
        and (change["kind"] != "create" or settings.block_rules.auto_apply_creates == "when_safe")
    }
    by_id = {change["id"]: change for change in run.changes or []}
    selected = set(eligible)
    while True:
        remove = {
            change_id
            for change_id in selected
            if not set(by_id[change_id].get("requires", [])) <= selected
        }
        if not remove:
            break
        selected -= remove
    if not selected:
        return None
    try:
        return apply(
            ActorContext("engine", auto_approved=True),
            session,
            plan_run_id,
            sorted(selected),
            confirm=True,
        )
    except ApplyError:
        failed_run = session.get(PlanRun, plan_run_id)
        return planning.to_out(failed_run) if failed_run is not None else None
