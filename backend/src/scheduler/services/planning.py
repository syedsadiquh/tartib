"""Build, classify and persist plan proposals (BE-13)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timedelta
from datetime import time as local_time
from enum import Enum
from hashlib import sha256
from typing import Any, Literal, cast
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine import (
    Change,
    Flag,
    Interval,
    PlanInput,
    PlanOutput,
    RuleCode,
    category_of,
    diff,
    plan,
)
from scheduler.engine.rules import Category
from scheduler.models import (
    OWNER_ID,
    Calendar,
    EngineLog,
    Habit,
    Placement,
    PlanRun,
    SuppressedChange,
    Task,
)
from scheduler.schemas.plan import (
    ChangeOut,
    FlagOut,
    PlanRunOut,
    PlanSummaryOut,
)
from scheduler.seed.defaults import SUPPRESSED_CHANGE_TTL_HOURS
from scheduler.services import jobs
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.settings import AppSettings, get_settings
from scheduler.services.snapshot import build

logger = logging.getLogger(__name__)


class PlanningError(ValueError):
    """An expected planning request cannot be completed as sent."""

    def __init__(self, code: str, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _canonical(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _canonical(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, datetime | date | local_time):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, ZoneInfo):
        return value.key
    if isinstance(value, dict):
        return {
            str(key): _canonical(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(
            (_canonical(item) for item in value), key=lambda item: json.dumps(item, sort_keys=True)
        )
    return value


def input_hash(inp: PlanInput) -> str:
    payload = json.dumps(_canonical(inp), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(payload.encode("utf-8")).hexdigest()


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: _jsonable(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, datetime | date | local_time):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    return value


def _range(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {"start": data["start"], "end": data["end"]}


def _calendar_for(
    session: Session,
    settings: AppSettings,
    change: Change,
) -> Calendar | None:
    if change.kind == "delete" and change.placement_id is not None:
        placement = session.get(Placement, change.placement_id)
        calendar_id = placement.calendar_id if placement is not None else None
    elif change.ref_type == "prayer":
        calendar_id = (
            settings.calendars.qada_calendar_id or settings.calendars.prayers_calendar_id
            if change.block_kind == "qada"
            else settings.calendars.prayers_calendar_id
        )
    elif change.ref_type == "habit":
        habit = session.get(Habit, change.ref_id)
        calendar_id = (
            habit.calendar_id
            if habit is not None and habit.calendar_id is not None
            else settings.calendars.habits_calendar_id
        )
    elif change.ref_type == "task":
        task = session.get(Task, change.ref_id)
        calendar_id = task.calendar_id if task is not None else None
    else:
        calendar_id = None
    return session.get(Calendar, calendar_id) if calendar_id is not None else None


def _calendar_gate(
    session: Session,
    settings: AppSettings,
    changes: list[Change],
) -> tuple[list[Change], list[Flag]]:
    accepted: list[Change] = []
    flags: list[Flag] = []
    for change in changes:
        calendar = _calendar_for(session, settings, change)
        if calendar is not None and calendar.enabled and calendar.writable:
            accepted.append(change)
            continue
        kind = "Qada" if change.block_kind == "qada" else change.ref_type.capitalize()
        detail = f"{kind} has no writable calendar — choose one in Settings → Calendars"
        flags.append(
            Flag(
                code=RuleCode.CALENDAR_UNROUTED,
                subject_type=change.ref_type,
                subject_id=change.ref_id,
                title=change.title,
                detail=detail,
            )
        )
    return accepted, flags


def _local_day_bounds(instant: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    day = instant.astimezone(tz).date()
    start = datetime.combine(day, local_time.min, tzinfo=tz)
    return start, start + timedelta(days=1)


def _already_logged(
    session: Session,
    rule: str,
    subject_type: str | None,
    subject_id: UUID | None,
    instant: datetime,
    tz: ZoneInfo,
) -> bool:
    start, end = _local_day_bounds(instant, tz)
    return (
        session.scalar(
            select(EngineLog.id)
            .where(
                EngineLog.user_id == OWNER_ID,
                EngineLog.rule == rule,
                EngineLog.subject_type == subject_type,
                EngineLog.subject_id == subject_id,
                EngineLog.ts >= start,
                EngineLog.ts < end,
            )
            .limit(1)
        )
        is not None
    )


def _new_flags(
    session: Session,
    flags: list[Flag],
    task_by_id: dict[UUID, Task],
    instant: datetime,
    tz: ZoneInfo,
) -> list[Flag]:
    result: list[Flag] = []
    for flag in flags:
        code = flag.code.value
        if flag.subject_type == "task":
            task = task_by_id.get(flag.subject_id)
            if task is not None and task.flag_code != code:
                result.append(flag)
            continue
        if not _already_logged(session, code, flag.subject_type, flag.subject_id, instant, tz):
            result.append(flag)
    return result


def _update_task_flags(
    out: PlanOutput,
    task_by_id: dict[UUID, Task],
    instant: datetime,
    actor: ActorContext,
) -> list[Flag]:
    flags_by_task = {flag.subject_id: flag for flag in out.flags if flag.subject_type == "task"}
    new: list[Flag] = []
    for task_id, task in task_by_id.items():
        before = (
            task.flag_code,
            task.flag_reason,
            task.flag_short_min,
            task.flag_raised_at,
            task.flag_reminded_on,
        )
        flag = flags_by_task.get(task_id)
        if flag is None:
            task.flag_code = None
            task.flag_reason = None
            task.flag_short_min = None
            task.flag_raised_at = None
            task.flag_reminded_on = None
            continue
        code = flag.code.value
        if task.flag_code != code:
            task.flag_code = code
            task.flag_reason = flag.detail
            task.flag_short_min = flag.short_min
            task.flag_raised_at = instant
            task.flag_reminded_on = None
            new.append(flag)
        else:
            task.flag_reason = flag.detail
            task.flag_short_min = flag.short_min
        after = (
            task.flag_code,
            task.flag_reason,
            task.flag_short_min,
            task.flag_raised_at,
            task.flag_reminded_on,
        )
        if before != after:
            stamp(actor, task)
    return new


def _write_log(
    session: Session,
    run_id: UUID,
    actor: ActorContext,
    rule: str,
    category: str,
    subject_type: str | None,
    subject_id: UUID | None,
    title: str,
    detail: str,
    effect: dict[str, Any],
) -> None:
    session.add(
        EngineLog(
            user_id=OWNER_ID,
            plan_run_id=run_id,
            rule=rule,
            category=category,
            subject_type=subject_type,
            subject_id=subject_id,
            title=title,
            detail=detail,
            effect=_jsonable(effect),
            actor=actor.actor,
            auto_approved=actor.auto_approved,
        )
    )


def _persist_logs(
    session: Session,
    run: PlanRun,
    actor: ActorContext,
    inp: PlanInput,
    out: PlanOutput,
    newly_logged_flags: list[Flag],
    routed_flags: list[Flag],
) -> None:
    tz = inp.settings.tz
    logged_keys: set[tuple[str, str | None, UUID | None, date]] = set()

    def day_key(
        rule: str, subject_type: str | None, subject_id: UUID | None
    ) -> tuple[str, str | None, UUID | None, date]:
        return rule, subject_type, subject_id, inp.now.astimezone(tz).date()

    for flag in newly_logged_flags:
        logged_keys.add(day_key(flag.code.value, flag.subject_type, flag.subject_id))
        _write_log(
            session,
            run.id,
            actor,
            flag.code.value,
            category_of(flag.code).value,
            flag.subject_type,
            flag.subject_id,
            flag.title,
            flag.detail,
            {
                "needed_min": flag.needed_min,
                "placed_min": flag.placed_min,
                "short_min": flag.short_min,
            },
        )
    for flag in routed_flags:
        key = day_key(flag.code.value, flag.subject_type, flag.subject_id)
        if key in logged_keys:
            continue
        if not _already_logged(
            session,
            flag.code.value,
            flag.subject_type,
            flag.subject_id,
            inp.now,
            tz,
        ):
            _write_log(
                session,
                run.id,
                actor,
                flag.code.value,
                category_of(flag.code).value,
                flag.subject_type,
                flag.subject_id,
                flag.title,
                flag.detail,
                {},
            )
            logged_keys.add(key)
    for entry in out.log:
        category = category_of(entry.rule)
        should_log = entry.rule == RuleCode.PRAYER_DRIFT or category == Category.HELD
        key = day_key(entry.rule.value, entry.subject_type, entry.subject_id)
        if (
            not should_log
            or key in logged_keys
            or _already_logged(
                session,
                entry.rule.value,
                entry.subject_type,
                entry.subject_id,
                inp.now,
                tz,
            )
        ):
            continue
        _write_log(
            session,
            run.id,
            actor,
            entry.rule.value,
            category.value,
            entry.subject_type,
            entry.subject_id,
            entry.title,
            entry.detail,
            dict(entry.effect),
        )
        logged_keys.add(key)


def _summary(changes: list[Change], flags: list[Flag]) -> dict[str, int]:
    return {
        "create": sum(change.kind == "create" for change in changes),
        "move": sum(change.kind == "move" for change in changes),
        "resize": sum(change.kind == "resize" for change in changes),
        "delete": sum(change.kind == "delete" for change in changes),
        "safe": sum(change.classification == "safe" for change in changes),
        "ask": sum(change.classification == "ask" for change in changes),
        "flags": len(flags),
    }


def _change_out(data: dict[str, Any]) -> ChangeOut:
    return ChangeOut.model_validate(
        {
            **data,
            "from_interval": _range(data.get("from_interval")),
            "to_interval": _range(data.get("to_interval")),
        }
    )


def _flag_out(data: dict[str, Any]) -> FlagOut:
    return FlagOut.model_validate(data)


def to_out(run: PlanRun) -> PlanRunOut:
    summary = run.summary or {
        "create": 0,
        "move": 0,
        "resize": 0,
        "delete": 0,
        "safe": 0,
        "ask": 0,
        "flags": 0,
    }
    return PlanRunOut(
        id=run.id,
        status=cast(
            Literal["running", "proposed", "applied", "rejected", "superseded", "failed", "empty"],
            run.status,
        ),
        trigger=run.trigger,
        started_at=run.started_at,
        changes=[_change_out(item) for item in run.changes or []],
        flags=[_flag_out(item) for item in run.flags or []],
        summary=PlanSummaryOut.model_validate(summary),
        auto_applied_count=len(run.accepted_change_ids or []) if run.auto_applied else 0,
        error=run.error,
    )


def run(
    actor: ActorContext,
    session: Session,
    trigger: str,
    *,
    drop_hints: bool = False,
    released: tuple[Interval, ...] = (),
) -> PlanRunOut:
    """Serialize a planning pass and persist one active proposed plan version."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("plan"))))
    started = time.perf_counter()
    instant = now()
    pending = PlanRun(
        user_id=OWNER_ID,
        trigger=trigger,
        status="running",
        input_hash=sha256(b"pending").hexdigest(),
        requested_by=actor.actor,
    )
    session.add(pending)
    session.flush()
    try:
        inp, current = build(session, instant, released)
        if drop_hints:
            inp = PlanInput(
                now=inp.now,
                settings=inp.settings,
                day_overrides=inp.day_overrides,
                meetings=inp.meetings,
                prayers=inp.prayers,
                fixed=inp.fixed,
                habits=inp.habits,
                tasks=inp.tasks,
                hints=(),
                released=inp.released,
            )
        pending.input_hash = input_hash(inp)
        out = plan(inp)
        changes, routed_flags = _calendar_gate(
            session, get_settings(session), diff(current, out, inp)
        )
        task_by_id = {
            task.id: task
            for task in session.scalars(
                select(Task).where(Task.user_id == OWNER_ID, Task.archived_at.is_(None))
            ).all()
        }
        new_task_flags = _update_task_flags(out, task_by_id, instant, actor)
        all_flags = [*out.flags, *routed_flags]
        new_flags = _new_flags(session, all_flags, task_by_id, instant, inp.settings.tz)
        newly_logged_flags = list(
            {
                (f.code.value, f.subject_type, f.subject_id): f
                for f in [*new_flags, *new_task_flags]
            }.values()
        )
        live_suppressions = set(
            session.scalars(
                select(SuppressedChange.change_id).where(
                    SuppressedChange.user_id == OWNER_ID,
                    SuppressedChange.expires_at > instant,
                )
            ).all()
        )
        changes = [change for change in changes if change.id not in live_suppressions]
        new_flags_by_key = {
            (flag.code.value, flag.subject_type, flag.subject_id): flag
            for flag in newly_logged_flags
        }
        has_new_flags = bool(new_flags_by_key)
        pending.changes = [_jsonable(change) for change in changes]
        pending.flags = [_jsonable(flag) for flag in all_flags]
        pending.summary = _summary(changes, all_flags)
        final_status = "proposed" if changes or has_new_flags else "empty"
        pending.finished_at = now()
        pending.duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        pending.decided_by = None
        pending.decided_auto_approved = False

        previous = session.scalars(
            select(PlanRun)
            .where(
                PlanRun.user_id == OWNER_ID, PlanRun.status == "proposed", PlanRun.id != pending.id
            )
            .order_by(PlanRun.started_at, PlanRun.id)
            .with_for_update()
        ).all()
        for old in previous:
            old.status = "superseded"
        session.flush()
        pending.status = final_status

        _persist_logs(session, pending, actor, inp, out, newly_logged_flags, routed_flags)
        ask_ids = sorted(change.id for change in changes if change.classification == "ask")
        if ask_ids:
            ask_hash = sha256(",".join(ask_ids).encode("utf-8")).hexdigest()
            jobs.enqueue(
                session,
                "push",
                {"kind": "plan_approval", "plan_run_id": str(pending.id), "change_ids": ask_ids},
                dedupe_key=f"plan_approval:{ask_hash}",
            )
        session.flush()
        if pending.status == "proposed":
            from scheduler.services.apply import auto_apply

            applied = auto_apply(session, pending.id)
            if applied is not None:
                return applied
        return to_out(pending)
    except Exception as exc:
        logger.exception("Plan run %s failed", pending.id)
        pending.status = "failed"
        pending.error = type(exc).__name__
        pending.finished_at = now()
        pending.duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        session.flush()
        return to_out(pending)


def get_current(session: Session) -> PlanRunOut | None:
    run_row = session.scalar(
        select(PlanRun)
        .where(PlanRun.user_id == OWNER_ID, PlanRun.status == "proposed")
        .order_by(PlanRun.started_at.desc(), PlanRun.id.desc())
        .limit(1)
    )
    return to_out(run_row) if run_row is not None else None


def get_run(session: Session, run_id: UUID) -> PlanRun | None:
    return session.scalar(select(PlanRun).where(PlanRun.id == run_id, PlanRun.user_id == OWNER_ID))


def list_runs(session: Session, limit: int) -> list[PlanRunOut]:
    return [
        to_out(row)
        for row in session.scalars(
            select(PlanRun)
            .where(PlanRun.user_id == OWNER_ID)
            .order_by(PlanRun.started_at.desc(), PlanRun.id.desc())
            .limit(limit)
        ).all()
    ]


def reject(
    actor: ActorContext,
    session: Session,
    run_id: UUID,
    change_ids: list[str] | None,
) -> PlanRunOut:
    run_row = get_run(session, run_id)
    if run_row is None:
        raise PlanningError("PLAN_NOT_FOUND", f"Plan run {run_id} does not exist.", 404)
    if run_row.status != "proposed":
        raise PlanningError("PLAN_NOT_PROPOSED", "Only the current proposed plan can be rejected.")
    current_ids = {str(change.get("id")) for change in run_row.changes or []}
    selected = current_ids if change_ids is None else set(change_ids)
    if not selected or not selected.issubset(current_ids):
        raise PlanningError("CHANGE_NOT_FOUND", "One or more change ids are not in this plan.", 404)
    instant = now()
    expires_at = instant + timedelta(hours=SUPPRESSED_CHANGE_TTL_HOURS)
    for change_id in sorted(selected):
        existing = session.get(SuppressedChange, change_id)
        if existing is None:
            session.add(
                SuppressedChange(
                    user_id=OWNER_ID,
                    change_id=change_id,
                    plan_run_id=run_row.id,
                    expires_at=expires_at,
                )
            )
        else:
            existing.plan_run_id = run_row.id
            existing.expires_at = expires_at
    run_row.changes = [
        change for change in run_row.changes or [] if str(change.get("id")) not in selected
    ]
    if not run_row.changes:
        run_row.status = "rejected"
        run_row.decided_by = actor.actor
        run_row.decided_auto_approved = actor.auto_approved
    else:
        summary = dict(run_row.summary or {})
        remaining = run_row.changes
        summary.update(
            {
                "create": sum(item.get("kind") == "create" for item in remaining),
                "move": sum(item.get("kind") == "move" for item in remaining),
                "resize": sum(item.get("kind") == "resize" for item in remaining),
                "delete": sum(item.get("kind") == "delete" for item in remaining),
                "safe": sum(item.get("classification") == "safe" for item in remaining),
                "ask": sum(item.get("classification") == "ask" for item in remaining),
            }
        )
        run_row.summary = summary
    session.flush()
    return to_out(run_row)
