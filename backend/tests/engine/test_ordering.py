from __future__ import annotations

from datetime import date
from uuid import UUID

from tests.fixtures.engine_builders import InputBuilder, at, settings

from scheduler.engine.ordering import order_tasks
from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State


def _builder() -> InputBuilder:
    return InputBuilder(
        now=at("2026-11-27 05:00"),
        engine_settings=settings(planning_window_days=1),
    )


def _add(builder: InputBuilder, task_id: int, **overrides: object) -> UUID:
    task_uuid = UUID(int=task_id)
    builder.task(id=task_uuid, **overrides)
    return task_uuid


def _run(builder: InputBuilder) -> tuple[State, list[UUID]]:
    state = State(builder.build())
    ordered = order_tasks(state)
    return state, [task.id for task in ordered]


def test_task_gate_table_first_matching_condition_wins() -> None:
    builder = _builder()
    _add(builder, 1, state="done")
    _add(builder, 2, archived=True)
    _add(builder, 3, remaining_min=None, priority_rank=None)
    _add(builder, 4, has_calendar=False)
    _add(builder, 5, remaining_min=0)
    _add(builder, 6, deferred_until=date(2026, 11, 28))
    expected_statuses = [
        (UUID(int=1), "skipped_state"),
        (UUID(int=2), "skipped_state"),
        (UUID(int=3), "blocked"),
        (UUID(int=4), "blocked"),
        (UUID(int=5), "skipped_state"),
        (UUID(int=6), "deferred"),
    ]

    state, ordered = _run(builder)

    assert ordered == []
    assert [(result.task_id, result.status) for result in state.task_results] == expected_statuses
    assert [flag.code for flag in state.flags] == [
        RuleCode.TASK_BLOCKED_MISSING_FIELDS,
        RuleCode.TASK_BLOCKED_NO_CALENDAR,
    ]
    assert [entry.rule for entry in state.log] == [
        RuleCode.TASK_BLOCKED_MISSING_FIELDS,
        RuleCode.TASK_BLOCKED_NO_CALENDAR,
        RuleCode.TASK_DEFERRED,
    ]


def test_missing_fields_detail_names_both_missing_values() -> None:
    builder = _builder()
    _add(builder, 1, remaining_min=None, priority_rank=None)

    state, _ = _run(builder)

    assert state.flags[0].detail == "Task needs estimate and priority"


def test_flagged_tasks_precede_deadline_order_and_null_deadline_is_last() -> None:
    builder = _builder()
    first = _add(builder, 1, deadline=None, priority_rank=10)
    flagged = _add(
        builder,
        2,
        deadline=at("2026-12-20 12:00"),
        previously_flagged=True,
    )
    deadline = _add(builder, 3, deadline=at("2026-11-28 12:00"), priority_rank=1)
    tie_later_id = _add(builder, 5, deadline=at("2026-11-28 12:00"), priority_rank=3)
    tie_earlier_id = _add(builder, 4, deadline=at("2026-11-28 12:00"), priority_rank=3)

    _, ordered = _run(builder)

    assert ordered == [flagged, tie_earlier_id, tie_later_id, deadline, first]


def test_stable_topological_order_keeps_chain_ahead_of_earlier_deadline() -> None:
    builder = _builder()
    a = _add(builder, 1, deadline=at("2026-12-10 12:00"))
    b = _add(builder, 2, depends_on=(a,), deadline=at("2026-12-05 12:00"))
    c = _add(builder, 3, depends_on=(b,), deadline=at("2026-11-28 12:00"))
    independent = _add(builder, 4, deadline=at("2026-11-27 06:00"))

    _, ordered = _run(builder)

    assert ordered == [independent, a, b, c]


def test_done_dependency_id_allows_dependency_outside_input() -> None:
    builder = _builder()
    done_id = UUID(int=55)
    task_id = _add(
        builder,
        1,
        depends_on=(done_id,),
        done_dependency_ids=frozenset({done_id}),
    )

    _, ordered = _run(builder)

    assert ordered == [task_id]


def test_unknown_incomplete_dependency_blocks_with_chain() -> None:
    builder = _builder()
    missing_id = UUID(int=55)
    dependent = _add(builder, 1, depends_on=(missing_id,))

    state, ordered = _run(builder)

    assert ordered == []
    assert state.task_results[0].task_id == dependent
    assert state.task_results[0].status == "blocked"
    assert state.flags[0].code == RuleCode.TASK_BLOCKED_DEPENDENCY
    assert state.flags[0].blocked_by == (missing_id,)
    assert state.flags[0].detail == f"Task waits for {missing_id}"


def test_blocked_dependency_propagates_to_dependent_chain() -> None:
    builder = _builder()
    blocked = _add(builder, 1, has_calendar=False)
    dependent = _add(builder, 2, depends_on=(blocked,))
    downstream = _add(builder, 3, depends_on=(dependent,))

    state, ordered = _run(builder)

    assert ordered == []
    assert [flag.subject_id for flag in state.flags] == [blocked, dependent, downstream]
    assert [result.task_id for result in state.task_results] == [blocked, dependent, downstream]
    assert state.flags[1].blocked_by == (blocked,)
    assert state.flags[2].blocked_by == (blocked, dependent)


def test_cycle_and_downstream_tasks_are_blocked() -> None:
    builder = _builder()
    a = _add(builder, 1, depends_on=(UUID(int=2),))
    b = _add(builder, 2, depends_on=(a,))
    c = _add(builder, 3, depends_on=(b,))

    state, ordered = _run(builder)

    assert ordered == []
    assert [flag.code for flag in state.flags] == [
        RuleCode.TASK_BLOCKED_DEPENDENCY,
        RuleCode.TASK_BLOCKED_DEPENDENCY,
        RuleCode.TASK_BLOCKED_DEPENDENCY,
    ]
    assert {flag.subject_id for flag in state.flags} == {a, b, c}
    assert state.flags[-1].blocked_by == (a, b)
