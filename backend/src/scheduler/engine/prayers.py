"""Prayer placement, protected-core shifting, drift flags, and qada stacking."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from scheduler.engine.occupancy import Occupied
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.timeutil import ceil_to_grid, floor_to_grid, local_dt
from scheduler.engine.types import Flag, Interval, LogEntry, PlannedBlock, PrayerDay, PrayerResult

_ORDER = {"fajr": 0, "dhuhr": 1, "jummah": 1, "asr": 2, "maghrib": 3, "isha": 4}


def _prayer_key(prayer: PrayerDay) -> tuple[date, int, str, int]:
    return (prayer.date, _ORDER.get(prayer.name, len(_ORDER)), prayer.name, prayer.instance_id.int)


def _title(prayer: PrayerDay) -> str:
    return prayer.name.replace("_", " ").title()


def _occupied_for(st: State, prayer: PrayerDay) -> list[Occupied]:
    ref = ("prayer", prayer.instance_id)
    return [item for item in st.occupancy.items if item.ref == ref]


def _blocked_interval(item: Occupied) -> Interval:
    end = (item.interval.end.astimezone(UTC) + timedelta(minutes=item.buffer_after_min)).astimezone(
        item.interval.end.tzinfo
    )
    return Interval(item.interval.start, end)


def _place(
    st: State,
    prayer: PrayerDay,
    start: datetime,
    state: str,
    rule: RuleCode,
    *,
    qada_index: int | None = None,
) -> PlannedBlock:
    duration = st.inp.settings.prayer_rules[prayer.name].duration_min
    end = (start.astimezone(UTC) + timedelta(minutes=duration)).astimezone(start.tzinfo)
    interval = Interval(start, end)
    title = _title(prayer)
    block_kind = "qada" if state == "qada" else "prayer"
    block = PlannedBlock(
        group_key=f"prayer:{prayer.date.isoformat()}:{prayer.name}",
        block_kind=block_kind,
        ref_type="prayer",
        ref_id=prayer.instance_id,
        occurrence_date=None,
        start=start,
        end=end,
        title=title,
        rule=rule,
        why=("Protected prayer placement",),
        meta={
            **({"drift": True} if prayer.drift_flag else {}),
            **({"qada_index": qada_index} if qada_index is not None else {}),
        },
    )
    st.planned_blocks.append(block)
    st.occupancy.add(
        Occupied(
            interval=interval,
            buffer_after_min=0,
            kind=block_kind,
            rank_key="prayers",
            ref=("prayer", prayer.instance_id),
            title=title,
        )
    )
    st.prayer_results.append(
        PrayerResult(
            instance_id=prayer.instance_id,
            state=state,
            start=start,
            end=end,
            qada_index=qada_index,
        )
    )
    if rule in (RuleCode.PRAYER_PLACED, RuleCode.PRAYER_SHIFTED):
        detail = format_title(
            rule,
            prayer=title,
            time=start.strftime("%H:%M"),
            **{"from": prayer.anchor.strftime("%H:%M"), "to": start.strftime("%H:%M")},
        )
    elif rule == RuleCode.PRAYER_QADA:
        detail = format_title(rule, prayer=title)
    else:
        detail = format_title(rule, prayer=title, n=qada_index or 1)
    st.log.append(
        LogEntry(
            rule=rule,
            subject_type="prayer",
            subject_id=prayer.instance_id,
            title=title,
            detail=detail,
            effect={"start": start.isoformat(), "end": end.isoformat(), "state": state},
        )
    )
    if prayer.drift_flag:
        drift = prayer.drift_min or 0
        st.flags.append(
            Flag(
                code=RuleCode.PRAYER_DRIFT,
                subject_type="prayer",
                subject_id=prayer.instance_id,
                title=title,
                detail=format_title(RuleCode.PRAYER_DRIFT, prayer=title, n=drift),
            )
        )
    return block


def _transition_gap_ok(st: State, interval: Interval) -> bool:
    gap = st.inp.settings.meeting_gap_min
    start = interval.start.astimezone(UTC)
    end = interval.end.astimezone(UTC)
    for item in st.occupancy.items:
        if item.kind != "meeting":
            continue
        meeting_start = item.interval.start.astimezone(UTC)
        meeting_end = item.interval.end.astimezone(UTC)
        gap_before = timedelta(minutes=gap)
        if start - gap_before < meeting_end <= start:
            return False
        if end <= meeting_start <= end + gap_before:
            return False
    return True


def _core_candidate(st: State, prayer: PrayerDay) -> datetime | None:
    settings = st.inp.settings
    duration = settings.prayer_rules[prayer.name].duration_min
    edge = settings.prayer_rules[prayer.name].edge_min
    core_start = (prayer.window_start.astimezone(UTC) + timedelta(minutes=edge)).astimezone(
        prayer.window_start.tzinfo
    )
    core_end = (prayer.window_end.astimezone(UTC) - timedelta(minutes=edge)).astimezone(
        prayer.window_end.tzinfo
    )
    if core_end.astimezone(UTC) - core_start.astimezone(UTC) < timedelta(minutes=duration):
        return None
    core = Interval(core_start, core_end)
    pref = Interval(
        prayer.anchor,
        (prayer.anchor.astimezone(UTC) + timedelta(minutes=duration)).astimezone(
            prayer.anchor.tzinfo
        ),
    )
    relevant = [
        item
        for item in st.occupancy.items
        if _blocked_interval(item).overlaps(core) or _blocked_interval(item).overlaps(pref)
    ]
    candidates = [
        core.start,
        (core.end.astimezone(UTC) - timedelta(minutes=duration)).astimezone(core.end.tzinfo),
        st.frames.window_start,
    ]
    for item in relevant:
        gap = settings.meeting_gap_min if item.kind == "meeting" else 0
        candidates.append(
            ceil_to_grid(
                (item.interval.end.astimezone(UTC) + timedelta(minutes=gap)).astimezone(
                    item.interval.end.tzinfo
                ),
                settings.slot_granularity_min,
                settings.tz,
            )
        )
        candidates.append(
            floor_to_grid(
                (
                    item.interval.start.astimezone(UTC) - timedelta(minutes=gap + duration)
                ).astimezone(item.interval.start.tzinfo),
                settings.slot_granularity_min,
                settings.tz,
            )
        )

    valid: list[datetime] = []
    for start in candidates:
        end = (start.astimezone(UTC) + timedelta(minutes=duration)).astimezone(start.tzinfo)
        candidate = Interval(start, end)
        if (
            start.astimezone(UTC) >= st.frames.window_start.astimezone(UTC)
            and core.contains(candidate)
            and not any(_blocked_interval(item).overlaps(candidate) for item in st.occupancy.items)
            and _transition_gap_ok(st, candidate)
        ):
            valid.append(start)
    if not valid:
        return None
    anchor = prayer.anchor.astimezone(UTC)
    return min(
        valid, key=lambda start: (abs((start.astimezone(UTC) - anchor).total_seconds()), start)
    )


def _flag(st: State, prayer: PrayerDay, code: RuleCode, detail: str) -> None:
    title = _title(prayer)
    st.flags.append(
        Flag(
            code=code,
            subject_type="prayer",
            subject_id=prayer.instance_id,
            title=title,
            detail=detail,
        )
    )
    st.log.append(
        LogEntry(
            rule=code,
            subject_type="prayer",
            subject_id=prayer.instance_id,
            title=title,
            detail=detail,
            effect={},
        )
    )


def _place_qadas(st: State, qadas: list[PrayerDay], isha: Occupied | None) -> None:
    settings = st.inp.settings
    if not qadas:
        return
    isha_prayers = [p for p in st.inp.prayers if p.date == qadas[0].date and p.name == "isha"]
    isha_window_end = isha_prayers[0].window_end if isha_prayers else qadas[0].window_end
    base = isha.interval.end if isha is not None else isha_window_end
    cursor = max(
        (base.astimezone(UTC) + timedelta(minutes=settings.qada_gap_min)).astimezone(base.tzinfo),
        st.frames.window_start,
        key=lambda value: value.astimezone(UTC),
    )
    cursor = ceil_to_grid(cursor, settings.slot_granularity_min, settings.tz)
    limit = local_dt(qadas[0].date + timedelta(days=1), time.min, settings.tz)
    for index, prayer in enumerate(qadas, start=1):
        if index > settings.qada_cap_per_day:
            _flag(
                st,
                prayer,
                RuleCode.PRAYER_QADA_CAP,
                format_title(RuleCode.PRAYER_QADA_CAP, date=prayer.date.isoformat()),
            )
            break
        duration = settings.prayer_rules[prayer.name].duration_min
        candidate = cursor
        found = True
        while True:
            end = (candidate.astimezone(UTC) + timedelta(minutes=duration)).astimezone(
                candidate.tzinfo
            )
            if end.astimezone(UTC) > limit.astimezone(UTC):
                found = False
                break
            interval = Interval(candidate, end)
            clashes = [
                _blocked_interval(item)
                for item in st.occupancy.items
                if _blocked_interval(item).overlaps(interval)
            ]
            if not clashes:
                break
            after = max(clash.end.astimezone(UTC) for clash in clashes)
            candidate = ceil_to_grid(
                after.astimezone(settings.tz), settings.slot_granularity_min, settings.tz
            )
        if not found:
            _flag(
                st,
                prayer,
                RuleCode.PRAYER_QADA_NO_ROOM,
                format_title(
                    RuleCode.PRAYER_QADA_NO_ROOM,
                    prayer=_title(prayer),
                    date=prayer.date.isoformat(),
                ),
            )
            continue
        code = RuleCode.PRAYER_QADA if index == 1 else RuleCode.PRAYER_QADA_STACKED
        _place(st, prayer, candidate, "qada", code, qada_index=index)
        cursor = (
            candidate.astimezone(UTC) + timedelta(minutes=duration + settings.qada_gap_min)
        ).astimezone(candidate.tzinfo)
        cursor = ceil_to_grid(cursor, settings.slot_granularity_min, settings.tz)


def place_prayers(st: State) -> None:
    """Place each prayer once, shifting within its protected core or stacking qada."""
    by_day: dict[date, list[PrayerDay]] = {}
    for prayer in sorted(st.inp.prayers, key=_prayer_key):
        by_day.setdefault(prayer.date, []).append(prayer)

    for day in sorted(by_day):
        qadas: list[PrayerDay] = []
        isha: Occupied | None = None
        for prayer in by_day[day]:
            fixed = _occupied_for(st, prayer)
            if fixed:
                if prayer.name == "isha":
                    isha = fixed[0]
                continue
            if prayer.state == "prayed":
                continue
            if prayer.state == "qada":
                qadas.append(prayer)
                continue
            if prayer.window_end.astimezone(UTC) <= st.frames.window_start.astimezone(UTC):
                continue
            duration = st.inp.settings.prayer_rules[prayer.name].duration_min
            preferred = Interval(
                prayer.anchor,
                (prayer.anchor.astimezone(UTC) + timedelta(minutes=duration)).astimezone(
                    prayer.anchor.tzinfo
                ),
            )
            if prayer.anchor.astimezone(UTC) >= st.frames.window_start.astimezone(UTC) and not any(
                _blocked_interval(item).overlaps(preferred) for item in st.occupancy.items
            ):
                _place(st, prayer, prayer.anchor, "normal", RuleCode.PRAYER_PLACED)
            else:
                start = _core_candidate(st, prayer)
                if start is None:
                    qadas.append(prayer)
                    continue
                _place(st, prayer, start, "shifted", RuleCode.PRAYER_SHIFTED)
            if prayer.name == "isha":
                isha = next(
                    item
                    for item in st.occupancy.items
                    if item.ref == ("prayer", prayer.instance_id)
                )
        _place_qadas(st, qadas, isha)
