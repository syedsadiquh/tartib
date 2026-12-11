"""Precedence-driven engine orchestration (03-engine §6.11)."""

from __future__ import annotations

from datetime import UTC

from scheduler.engine.fixed import place_frozen, place_meetings, place_pinned
from scheduler.engine.flags import collect_flags
from scheduler.engine.habits import place_habits
from scheduler.engine.invariants import check
from scheduler.engine.prayers import place_prayers
from scheduler.engine.state import State
from scheduler.engine.tasks import place_tasks
from scheduler.engine.types import PlanInput, PlanOutput
from scheduler.engine.why import build_why


def _place_office_hours(st: State) -> None:
    """Office hours are a rank-aware constraint, not a placed block."""


def _place_backlog(st: State) -> None:
    """Backlog tasks remain outside the planning window until promoted."""


def _output(st: State) -> PlanOutput:
    blocks = tuple(
        sorted(
            st.planned_blocks,
            key=lambda block: (block.start.astimezone(UTC), block.group_key),
        )
    )
    flags = collect_flags(st)
    log = tuple(
        sorted(
            st.log,
            key=lambda entry: (
                entry.rule.value,
                entry.subject_type,
                entry.subject_id.int,
                entry.detail,
            ),
        )
    )
    tasks = tuple(sorted(st.task_results, key=lambda result: result.task_id.int))
    habits = tuple(sorted(st.habit_results, key=lambda result: (result.date, result.habit_id.int)))
    prayers = tuple(
        sorted(
            st.prayer_results,
            key=lambda result: (result.start.astimezone(UTC), result.instance_id.int),
        )
    )
    return PlanOutput(
        blocks=blocks,
        flags=flags,
        log=log,
        tasks=tasks,
        habits=habits,
        prayers=prayers,
    )


def plan(inp: PlanInput) -> PlanOutput:
    """Build a deterministic plan using the configured category precedence."""
    st = State(inp)
    place_frozen(st)
    phases = {
        "meetings": place_meetings,
        "prayers": place_prayers,
        "office_hours": _place_office_hours,
        "pinned": place_pinned,
        "habits": place_habits,
        "tasks": place_tasks,
        "backlog": _place_backlog,
    }
    for key in inp.settings.precedence:
        phases[key](st)
    build_why(st)
    out = _output(st)
    check(out, inp)
    return out
