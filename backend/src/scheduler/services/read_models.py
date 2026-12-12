"""Batch-loaded Today and Week views (BE-17)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, cast
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine.timeutil import local_date
from scheduler.models import (
    OWNER_ID,
    AppSetting,
    Calendar,
    EngineLog,
    ExternalEvent,
    Habit,
    HabitOccurrence,
    Placement,
    PlanRun,
    PrayerInstance,
    Task,
)
from scheduler.schemas.today import (
    BlockOut,
    CurrentBlockOut,
    EngineNoticeOut,
    HabitTodayOut,
    NextPrayerOut,
    PlanBadgeOut,
    ProposalBlockOut,
    TodayOut,
    TodayStatsOut,
    WeekDayOut,
    WeekOut,
)
from scheduler.services.settings_models import GeneralSettings, WorkingHoursSettings


def _settings(session: Session) -> tuple[ZoneInfo, WorkingHoursSettings, dict[str, Any]]:
    data: dict[str, Any] = dict(
        session.execute(
            select(AppSetting.section, AppSetting.data).where(
                AppSetting.user_id == OWNER_ID,
                AppSetting.section.in_(["general", "working_hours", "calendars"]),
            )
        ).all()
    )
    general = GeneralSettings.model_validate(data["general"])
    return (
        ZoneInfo(general.timezone),
        WorkingHoursSettings.model_validate(data["working_hours"]),
        data["calendars"],
    )


def _minutes(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() // 60))


def _block(
    placement: Placement,
    tasks: dict[UUID, Task],
    habits: dict[UUID, Habit],
    occurrences: dict[UUID, HabitOccurrence],
    prayers: dict[UUID, PrayerInstance],
    calendars: dict[UUID, Calendar],
) -> BlockOut:
    meta = placement.meta or {}
    is_pinned = placement.pinned or placement.owner == "user"
    calendar = calendars.get(placement.calendar_id)
    placement_kind = (
        "pinned"
        if is_pinned
        else cast(Literal["meeting", "prayer", "qada", "habit", "task_chunk"], placement.kind)
    )
    if placement.ref_type == "task":
        task = tasks.get(placement.ref_id)
        title = task.title if task else "Task"
        state = task.state if task else "scheduled"
        effort = task.effort_key if task else None
        priority = task.priority_key if task else None
        is_ai = bool(task and task.created_by.startswith("agent:"))
        is_auto = bool(task and task.created_auto_approved)
    elif placement.ref_type == "habit":
        occurrence = occurrences.get(placement.ref_id)
        habit = habits.get(occurrence.habit_id) if occurrence else None
        title = habit.name if habit else "Habit"
        state = occurrence.state if occurrence else "scheduled"
        effort = None
        priority = habit.priority_key if habit else None
        is_ai = bool(habit and habit.created_by.startswith("agent:"))
        is_auto = bool(habit and habit.created_auto_approved)
    else:
        prayer = prayers.get(placement.ref_id)
        title = prayer.name.capitalize() if prayer else "Prayer"
        state = prayer.state if prayer else "normal"
        effort = priority = None
        is_ai = is_auto = False
    return BlockOut(
        id=placement.id,
        kind=placement_kind,
        title=title,
        start=placement.start_at,
        end=placement.end_at,
        minutes=_minutes(placement.start_at, placement.end_at),
        ref_type=placement.ref_type,
        ref_id=placement.ref_id,
        calendar_color=calendar.color if calendar is not None else "",
        effort_key=effort,
        priority_key=priority,
        state=state,
        pinned=is_pinned,
        compressed_from=meta.get("compressed_from"),
        chunk_index=meta.get("chunk_index"),
        chunk_count=meta.get("chunk_count"),
        overflow=bool(meta.get("overflow", False)),
        why=list(meta.get("why", [])),
        is_ai=is_ai,
        is_auto=is_auto,
        subtitle=str(meta.get("subtitle", "")),
        rule=meta.get("rule"),
    )


def _proposal_blocks(
    run: PlanRun | None,
    start: datetime,
    end: datetime,
    tasks: dict[UUID, Task],
    habits: dict[UUID, Habit],
    placements: dict[UUID, Placement],
    calendars: dict[UUID, Calendar],
    calendar_settings: dict[str, Any],
) -> list[ProposalBlockOut]:
    if run is None:
        return []
    results: list[ProposalBlockOut] = []
    for change in run.changes or []:
        interval = change.get("to_interval") or change.get("from_interval")
        if interval is None:
            continue
        change_start = datetime.fromisoformat(interval["start"])
        change_end = datetime.fromisoformat(interval["end"])
        if change_start >= end or change_end <= start:
            continue
        ref_id = UUID(change["ref_id"])
        calendar_id: UUID | None = None
        placement_id = UUID(change["placement_id"]) if change.get("placement_id") else None
        if placement_id and placement_id in placements:
            calendar_id = placements[placement_id].calendar_id
        elif change["ref_type"] == "task" and ref_id in tasks:
            calendar_id = tasks[ref_id].calendar_id
        elif change["ref_type"] == "habit" and ref_id in habits:
            calendar_id = habits[ref_id].calendar_id
        elif change["ref_type"] == "prayer":
            raw_id = (
                calendar_settings.get("qada_calendar_id")
                if change["block_kind"] == "qada"
                else calendar_settings.get("prayers_calendar_id")
            )
            calendar_id = UUID(raw_id) if raw_id else None
        color = calendars[calendar_id].color if calendar_id in calendars else ""
        actions = ["accept", "not_now"]
        if change["ref_type"] == "task":
            actions.append("later_date")
        if change["kind"] in {"create", "move"} and change["ref_type"] in {"task", "habit"}:
            actions.append("drag")
        results.append(
            ProposalBlockOut(
                change_id=change["id"],
                kind=change["kind"],
                classification=change["classification"],
                title=change["title"],
                ref_type=change["ref_type"],
                ref_id=ref_id,
                task_id=ref_id if change["ref_type"] == "task" else None,
                block_kind=change["block_kind"],
                calendar_color=color,
                from_interval=change.get("from_interval"),
                to_interval=change.get("to_interval"),
                rule=change["rule"],
                reason=change["reason"],
                why=list(change["why"]),
                requires=list(change["requires"]),
                actions=actions,
            )
        )

    def proposal_sort_key(item: ProposalBlockOut) -> tuple[datetime, str]:
        interval = item.to_interval or item.from_interval or {}
        return interval.get("start", datetime.min), item.change_id

    return sorted(results, key=proposal_sort_key)


def _read_range(
    session: Session,
    start_day: date,
    days: int,
    settings: tuple[ZoneInfo, WorkingHoursSettings, dict[str, Any]],
) -> tuple[
    list[BlockOut],
    dict[date, list[BlockOut]],
    dict[UUID, Task],
    dict[UUID, Habit],
    dict[date, list[HabitOccurrence]],
    dict[UUID, PrayerInstance],
    dict[UUID, Calendar],
    dict[UUID, Placement],
    PlanRun | None,
    list[EngineLog],
    ZoneInfo,
    WorkingHoursSettings,
    dict[str, Any],
]:
    tz, working_hours, calendar_settings = settings
    start_at = datetime.combine(start_day, time.min, tzinfo=tz)
    end_at = datetime.combine(start_day + timedelta(days=days), time.min, tzinfo=tz)
    end_day = start_day + timedelta(days=days)
    placement_rows = session.scalars(
        select(Placement)
        .where(
            Placement.user_id == OWNER_ID,
            Placement.status == "active",
            Placement.start_at < end_at,
            Placement.end_at > start_at,
        )
        .order_by(Placement.start_at, Placement.id)
    ).all()
    task_rows = session.scalars(
        select(Task).where(Task.user_id == OWNER_ID, Task.archived_at.is_(None))
    ).all()
    habit_rows = session.scalars(
        select(Habit).where(Habit.user_id == OWNER_ID, Habit.archived_at.is_(None))
    ).all()
    occurrence_rows = session.scalars(
        select(HabitOccurrence)
        .where(HabitOccurrence.date >= start_day, HabitOccurrence.date < end_day)
        .order_by(HabitOccurrence.date, HabitOccurrence.habit_id)
    ).all()
    prayer_rows = session.scalars(
        select(PrayerInstance)
        .where(
            PrayerInstance.user_id == OWNER_ID,
            PrayerInstance.date >= start_day,
            PrayerInstance.date < end_day,
        )
        .order_by(PrayerInstance.date, PrayerInstance.anchor_at, PrayerInstance.id)
    ).all()
    calendar_event_rows = session.execute(
        select(Calendar, ExternalEvent)
        .outerjoin(
            ExternalEvent,
            and_(
                ExternalEvent.calendar_id == Calendar.id,
                ExternalEvent.cancelled.is_(False),
                ExternalEvent.transparency == "opaque",
                ExternalEvent.response_status.is_distinct_from("declined"),
                ExternalEvent.start_at < end_at,
                ExternalEvent.end_at > start_at,
            ),
        )
        .where(Calendar.user_id == OWNER_ID, Calendar.enabled.is_(True))
        .order_by(Calendar.id, ExternalEvent.start_at, ExternalEvent.id)
    ).all()
    calendar_map = {calendar.id: calendar for calendar, _event in calendar_event_rows}
    task_map = {item.id: item for item in task_rows}
    habit_map = {item.id: item for item in habit_rows}
    occurrence_map = {item.id: item for item in occurrence_rows}
    occurrences_by_day: dict[date, list[HabitOccurrence]] = defaultdict(list)
    for occurrence in occurrence_rows:
        occurrences_by_day[occurrence.date].append(occurrence)
    prayer_map = {item.id: item for item in prayer_rows}
    # The outer join can return several events for one calendar; collect them without another query.
    event_rows = [event for _calendar, event in calendar_event_rows if event is not None]
    blocks_by_day: dict[date, list[BlockOut]] = defaultdict(list)
    all_blocks: list[BlockOut] = []
    placement_map = {item.id: item for item in placement_rows}
    for placement in placement_rows:
        block = _block(placement, task_map, habit_map, occurrence_map, prayer_map, calendar_map)
        all_blocks.append(block)
        blocks_by_day[local_date(block.start, tz)].append(block)
    for event in event_rows:
        calendar = calendar_map[event.calendar_id]
        if (
            not calendar.read_meetings
            or not calendar.treat_as_busy
            or event.start_at is None
            or event.end_at is None
        ):
            continue
        block = BlockOut(
            id=event.id,
            kind="meeting",
            title=event.summary,
            start=event.start_at,
            end=event.end_at,
            minutes=_minutes(event.start_at, event.end_at),
            ref_type="meeting",
            ref_id=event.id,
            calendar_color=calendar.color,
            state="busy",
            pinned=False,
        )
        all_blocks.append(block)
        blocks_by_day[local_date(block.start, tz)].append(block)
    for values in blocks_by_day.values():
        values.sort(key=lambda item: (item.start, item.end, item.id.int))
    all_blocks.sort(key=lambda item: (item.start, item.end, item.id.int))

    proposed_and_logs = session.execute(
        select(PlanRun, EngineLog)
        .select_from(PlanRun)
        .join(EngineLog, PlanRun.id == EngineLog.plan_run_id, full=True)
        .where(
            or_(
                PlanRun.status == "proposed",
                and_(
                    EngineLog.ts >= now() - timedelta(hours=24),
                    EngineLog.category.in_(["shrink", "held", "release"]),
                ),
            )
        )
        .order_by(EngineLog.ts.desc().nullslast(), PlanRun.started_at.desc().nullslast())
    ).all()
    run = next(
        (
            plan
            for plan, _log in proposed_and_logs
            if plan is not None and plan.status == "proposed"
        ),
        None,
    )
    logs = [log for _plan, log in proposed_and_logs if log is not None]
    return (
        all_blocks,
        blocks_by_day,
        task_map,
        habit_map,
        dict(occurrences_by_day),
        prayer_map,
        calendar_map,
        placement_map,
        run,
        logs,
        tz,
        working_hours,
        calendar_settings,
    )


def _day_summary(
    blocks: list[BlockOut],
    occurrences: list[HabitOccurrence],
    prayers: list[PrayerInstance],
    tasks: dict[UUID, Task],
    day: date,
    tz: ZoneInfo,
) -> tuple[int, int, int]:
    planned = sum(block.minutes for block in blocks)
    habit_done = sum(item.actual_min for item in occurrences if item.state == "done")
    prayer_done = sum(
        item.duration_min for item in prayers if item.date == day and item.state == "prayed"
    )
    done = habit_done + prayer_done
    deadlines = sum(
        1
        for task in tasks.values()
        if task.deadline is not None and task.deadline.astimezone(tz).date() == day
    )
    return planned, done, deadlines


def today(
    session: Session, *, instant: datetime | None = None, proposals: bool = False
) -> TodayOut:
    instant = instant or now()
    settings = _settings(session)
    tz = settings[0]
    day = local_date(instant, tz)
    (
        all_blocks,
        blocks_by_day,
        tasks,
        habits,
        occurrences_by_day,
        prayers,
        calendars,
        placement_map,
        run,
        logs,
        tz,
        working_hours,
        calendar_settings,
    ) = _read_range(session, day, 2, settings)
    day_blocks = blocks_by_day.get(day, [])
    current_candidates = [
        block
        for block in day_blocks
        if block.start <= instant < block.end and block.kind != "meeting"
    ]
    current_base = current_candidates[0] if current_candidates else None
    current_block = None
    if current_base is not None:
        progress = 0
        if current_base.ref_type == "task" and current_base.ref_id in tasks:
            progress = min(current_base.minutes, tasks[current_base.ref_id].logged_min)
        elif current_base.ref_type == "habit":
            occurrence = next(
                (row for row in occurrences_by_day.get(day, []) if row.id == current_base.ref_id),
                None,
            )
            progress = min(current_base.minutes, occurrence.actual_min) if occurrence else 0
        current_block = CurrentBlockOut(
            **current_base.model_dump(), progress_min=progress, actions=["+15", "+30", "done"]
        )

    next_candidates: list[tuple[datetime, PrayerInstance]] = []
    for prayer in prayers.values():
        if prayer.date < day or prayer.state == "prayed":
            continue
        if prayer.state == "qada":
            continue
        placement = next(
            (
                item
                for item in placement_map.values()
                if item.ref_type == "prayer" and item.ref_id == prayer.id and item.kind == "prayer"
            ),
            None,
        )
        prayer_start = placement.start_at if placement else prayer.anchor_at
        if prayer_start >= instant:
            next_candidates.append((prayer_start, prayer))
    next_candidates.sort(key=lambda item: (item[0], item[1].id.int))
    next_prayer = None
    if next_candidates:
        start_at, prayer = next_candidates[0]
        previous = [
            item.anchor_at
            for item in prayers.values()
            if item.date == day and item.anchor_at < start_at
        ]
        progress_pct = 0
        if previous and start_at > previous[-1] and instant > previous[-1]:
            progress_pct = min(
                100,
                max(
                    0,
                    int(
                        (instant - previous[-1]).total_seconds()
                        * 100
                        / (start_at - previous[-1]).total_seconds()
                    ),
                ),
            )
        next_prayer = NextPrayerOut(
            name=prayer.name,
            start=start_at,
            countdown_min=max(0, int((start_at - instant).total_seconds() // 60)),
            progress_pct=progress_pct,
        )

    due_occurrences = occurrences_by_day.get(day, [])
    habit_rows: list[HabitTodayOut] = []
    for habit in sorted(habits.values(), key=lambda item: (item.name.casefold(), item.id.int)):
        if day.isoweekday() not in habit.weekdays or day < habit.active_from:
            continue
        occurrence = next((item for item in due_occurrences if item.habit_id == habit.id), None)
        warning = "one more ends it" if habit.consecutive_skips == 2 else None
        habit_rows.append(
            HabitTodayOut(
                habit_id=habit.id,
                name=habit.name,
                state=occurrence.state if occurrence else "scheduled",
                planned_min=occurrence.planned_min
                if occurrence and occurrence.planned_min is not None
                else habit.ideal_min,
                actual_min=occurrence.actual_min if occurrence else 0,
                streak=habit.streak_current,
                warning=warning,
            )
        )
    planned, done, _deadlines = _day_summary(
        day_blocks, due_occurrences, list(prayers.values()), tasks, day, tz
    )
    hours = working_hours.days.get(day.isoweekday())
    usable = (
        _minutes(
            datetime.combine(day, hours.earliest_block, tzinfo=tz),
            datetime.combine(day, hours.latest_block_end, tzinfo=tz),
        )
        if hours
        else 0
    )
    notices = [
        EngineNoticeOut(rule=log.rule, title=log.title, detail=log.detail, ts=log.ts)
        for log in logs[:20]
    ]
    task_flags = sum(task.flag_code is not None for task in tasks.values())
    plan_badge = PlanBadgeOut(
        proposed_run_id=run.id if run else None,
        ask_count=sum(item["classification"] == "ask" for item in (run.changes or []))
        if run
        else 0,
        safe_count=sum(item["classification"] == "safe" for item in (run.changes or []))
        if run
        else 0,
    )
    proposal_blocks = (
        _proposal_blocks(
            run,
            datetime.combine(day, time.min, tzinfo=tz),
            datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz),
            tasks,
            habits,
            placement_map,
            calendars,
            calendar_settings,
        )
        if proposals
        else []
    )
    upcoming = [item for item in day_blocks if item.start > instant][:3]
    return TodayOut(
        date=day,
        now=instant,
        stats=TodayStatsOut(
            planned_min=planned,
            done_min=done,
            left_min=max(0, planned - done),
            slack_min=max(0, usable - planned),
        ),
        current_block=current_block,
        next_prayer=next_prayer,
        timeline=day_blocks,
        habits_today=habit_rows,
        engine_notices=notices,
        up_next=upcoming,
        plan=plan_badge,
        flags_count=task_flags + (len(run.flags or []) if run else 0),
        proposals=proposal_blocks,
    )


def week(session: Session, start_day: date | None = None, *, proposals: bool = False) -> WeekOut:
    settings = _settings(session)
    tz = settings[0]
    start_day = start_day or local_date(now(), tz)
    (
        _all_blocks,
        blocks_by_day,
        tasks,
        habits,
        occurrences_by_day,
        prayers,
        calendars,
        placement_map,
        run,
        _logs,
        tz,
        _working,
        calendar_settings,
    ) = _read_range(session, start_day, 7, settings)
    results: list[WeekDayOut] = []
    total = 0
    for offset in range(7):
        day = start_day + timedelta(days=offset)
        day_blocks = blocks_by_day.get(day, [])
        occurrences = occurrences_by_day.get(day, [])
        planned, done, deadlines = _day_summary(
            day_blocks, occurrences, list(prayers.values()), tasks, day, tz
        )
        short = sum(
            task.flag_short_min or 0
            for task in tasks.values()
            if task.deadline is not None and task.deadline.astimezone(tz).date() == day
        )
        results.append(
            WeekDayOut(
                date=day,
                label=day.strftime("%a"),
                planned_min=planned,
                done_min=done,
                deadlines=deadlines,
                overload={"short_min": short} if short else None,
                blocks=day_blocks,
            )
        )
        total += planned
    proposal_blocks = (
        _proposal_blocks(
            run,
            datetime.combine(start_day, time.min, tzinfo=tz),
            datetime.combine(start_day + timedelta(days=7), time.min, tzinfo=tz),
            tasks,
            habits,
            placement_map,
            calendars,
            calendar_settings,
        )
        if proposals
        else []
    )
    return WeekOut(days=results, total_planned_min=total, proposals=proposal_blocks)
