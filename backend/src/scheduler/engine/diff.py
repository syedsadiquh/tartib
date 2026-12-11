"""Deterministic current-to-planned calendar changes (03-engine §8)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date
from hashlib import sha1
from uuid import UUID

from scheduler.engine.classify import classify
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.timeutil import local_date
from scheduler.engine.types import (
    Change,
    CurrentBlock,
    Interval,
    PlanInput,
    PlannedBlock,
    PlanOutput,
)


def _same_interval(left: Interval, right: Interval) -> bool:
    return left.start.astimezone(UTC) == right.start.astimezone(UTC) and left.end.astimezone(
        UTC
    ) == right.end.astimezone(UTC)


def _interval_key(interval: Interval | None) -> str:
    if interval is None:
        return ""
    return f"{interval.start.isoformat()},{interval.end.isoformat()}"


def _change_id(kind: str, group_key: str, old: Interval | None, new: Interval | None) -> str:
    source = f"{kind}|{group_key}|{_interval_key(old)}|{_interval_key(new)}"
    return f"c_{sha1(source.encode('utf-8')).hexdigest()[:12]}"


def _source_ref_id(current: CurrentBlock) -> UUID:
    if current.ref_type == "habit":
        parts = current.group_key.split(":")
        if len(parts) > 1:
            try:
                return UUID(parts[1])
            except ValueError:
                return current.ref_id
    return current.ref_id


def _delete_rule(current: CurrentBlock, inp: PlanInput) -> tuple[RuleCode, str]:
    if current.ref_type == "task":
        task = next((item for item in inp.tasks if item.id == current.ref_id), None)
        if task is not None:
            if task.archived or task.state in {"done", "skipped", "backlog"}:
                return RuleCode.PRECLEAN_SOURCE_CLOSED, f"task {task.state}"
            if task.deferred_until is not None and task.deferred_until > local_date(
                current.start, inp.settings.tz
            ):
                return RuleCode.PRECLEAN_SOURCE_CLOSED, "task deferred"
    elif current.ref_type == "habit":
        parts = current.group_key.split(":")
        if len(parts) >= 3:
            try:
                habit_id = UUID(parts[1])
                occurrence_day = date.fromisoformat(parts[2])
            except ValueError:
                return RuleCode.PRECLEAN_NO_LONGER_FITS, "no longer fits"
            habit = next((item for item in inp.habits if item.id == habit_id), None)
            if habit is not None:
                occurrence = habit.occurrences.get(occurrence_day)
                if habit.state in {"ended", "archived"}:
                    return RuleCode.PRECLEAN_SOURCE_CLOSED, f"habit {habit.state}"
                if occurrence is not None and occurrence.state in {"skipped", "done"}:
                    return RuleCode.PRECLEAN_SOURCE_CLOSED, f"habit {occurrence.state}"
    elif current.ref_type == "prayer":
        prayer = next((item for item in inp.prayers if item.instance_id == current.ref_id), None)
        if prayer is not None and prayer.state == "prayed":
            return RuleCode.PRECLEAN_SOURCE_CLOSED, "prayer marked prayed"
    return RuleCode.PRECLEAN_NO_LONGER_FITS, "no longer fits"


def _rule_reason(block: PlannedBlock, source: CurrentBlock | None, inp: PlanInput) -> str:
    interval = Interval(block.start, block.end)
    source_start = source.start if source is not None else block.start
    local_start = block.start.astimezone(inp.settings.tz)
    title = format_title(
        block.rule,
        prayer=block.title,
        habit=block.title,
        task=block.title,
        title=block.title,
        day=local_start.strftime("%a"),
        time=local_start.strftime("%H:%M"),
        **{"from": source_start.strftime("%H:%M")},
        to=local_start.strftime("%H:%M"),
        n=block.meta.get("qada_index", interval.minutes()),
        ideal=block.meta.get(
            "compressed_from", interval.minutes() + block.meta.get("compressed_min", 0)
        ),
        more=0,
        min=block.meta.get("min_min", 0),
        date=local_start.date().isoformat(),
        other="",
        placed=interval.minutes(),
        short=0,
        fields="",
        dep="",
        kind=block.block_kind,
        reason="source closed",
    )
    parts = [*block.why]
    if title:
        parts.append(title)
    return " — ".join(parts) if parts else block.title


def _delta(kind: str, old: Interval | None, new: Interval | None) -> int:
    if kind == "move" and old is not None and new is not None:
        return int((new.start.astimezone(UTC) - old.start.astimezone(UTC)).total_seconds() // 60)
    if kind == "resize" and old is not None and new is not None:
        return new.minutes() - old.minutes()
    if kind == "create" and new is not None:
        return new.minutes()
    if kind == "delete" and old is not None:
        return -old.minutes()
    return 0


def _make_change(
    kind: str,
    group_key: str,
    source: CurrentBlock | None,
    target: PlannedBlock | None,
    inp: PlanInput,
) -> Change:
    old = Interval(source.start, source.end) if source is not None else None
    new = Interval(target.start, target.end) if target is not None else None
    if target is not None:
        ref_type = target.ref_type
        ref_id = target.ref_id
        block_kind = target.block_kind
        title = target.title
        rule = target.rule
        why = target.why
        meta = target.meta
    else:
        assert source is not None
        ref_type = source.ref_type
        ref_id = _source_ref_id(source)
        block_kind = source.block_kind
        title = source.title
        rule, delete_reason = _delete_rule(source, inp)
        why = ()
        meta = {}
    cross_day = (
        old is not None
        and new is not None
        and local_date(old.start, inp.settings.tz) != local_date(new.start, inp.settings.tz)
    )
    reason = (
        _rule_reason(target, source, inp)
        if target is not None
        else format_title(rule, title=title, reason=delete_reason)
    )
    return Change(
        id=_change_id(kind, group_key, old, new),
        kind=kind,
        group_key=group_key,
        ref_type=ref_type,
        ref_id=ref_id,
        placement_id=source.placement_id if source is not None else None,
        block_kind=block_kind,
        title=title,
        from_interval=old,
        to_interval=new,
        cross_day=cross_day,
        delta_min=_delta(kind, old, new),
        rule=rule,
        reason=reason.replace("\n", " "),
        why=why,
        classification="ask",
        requires=(),
        meta=meta,
    )


def _requires(changes: list[Change]) -> list[Change]:
    direct: dict[str, set[str]] = {change.id: set() for change in changes}
    for change in changes:
        if change.to_interval is None:
            continue
        for other in changes:
            if change.id == other.id or other.from_interval is None:
                continue
            if change.to_interval.overlaps(other.from_interval):
                direct[change.id].add(other.id)

    result: list[Change] = []
    for change in changes:
        closure: set[str] = set()
        pending = sorted(direct[change.id], reverse=True)
        while pending:
            required_id = pending.pop()
            if required_id in closure:
                continue
            closure.add(required_id)
            pending.extend(sorted(direct.get(required_id, ()), reverse=True))
        required = tuple(sorted(closure))
        with_requires = replace(change, requires=required)
        result.append(with_requires)
    return result


def diff(current: list[CurrentBlock], out: PlanOutput, inp: PlanInput) -> list[Change]:
    """Compare current engine placements to the plan and classify each edit."""
    current_groups: dict[str, list[CurrentBlock]] = {}
    planned_groups: dict[str, list[PlannedBlock]] = {}
    for current_block in current:
        current_groups.setdefault(current_block.group_key, []).append(current_block)
    for planned_block in out.blocks:
        planned_groups.setdefault(planned_block.group_key, []).append(planned_block)

    changes: list[Change] = []
    for group_key in sorted(set(current_groups) | set(planned_groups)):
        old_blocks = sorted(
            current_groups.get(group_key, []),
            key=lambda block: (block.start.astimezone(UTC), block.placement_id.int),
        )
        new_blocks = sorted(
            planned_groups.get(group_key, []),
            key=lambda block: (block.start.astimezone(UTC), block.group_key, block.ref_id.int),
        )
        unmatched_old: list[CurrentBlock] = []
        unmatched_new: list[PlannedBlock] = []
        remaining_old = list(old_blocks)
        for planned in new_blocks:
            planned_interval = Interval(planned.start, planned.end)
            exact = next(
                (
                    index
                    for index, block in enumerate(remaining_old)
                    if _same_interval(Interval(block.start, block.end), planned_interval)
                ),
                None,
            )
            if exact is None:
                unmatched_new.append(planned)
            else:
                remaining_old.pop(exact)
        unmatched_old.extend(remaining_old)

        paired_count = min(len(unmatched_old), len(unmatched_new))
        for index in range(paired_count):
            old_block = unmatched_old[index]
            new_block = unmatched_new[index]
            old = Interval(old_block.start, old_block.end)
            new = Interval(new_block.start, new_block.end)
            kind = (
                "resize"
                if old.start.astimezone(UTC) == new.start.astimezone(UTC)
                or old.end.astimezone(UTC) == new.end.astimezone(UTC)
                else "move"
            )
            changes.append(_make_change(kind, group_key, old_block, new_block, inp))
        for planned in unmatched_new[paired_count:]:
            changes.append(_make_change("create", group_key, None, planned, inp))
        for old_block in unmatched_old[paired_count:]:
            changes.append(_make_change("delete", group_key, old_block, None, inp))

    closed = _requires(changes)
    return [replace(change, classification=classify(change, inp, out)) for change in closed]
