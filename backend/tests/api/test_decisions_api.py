"""BE-16 decision summary and day-override API coverage."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from tests.fixtures.engine_builders import InputBuilder, at
from tests.fixtures.engine_builders import settings as engine_settings

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.engine.types import DayFrameRule, OccurrenceIn
from scheduler.models import OWNER_ID, Habit, HabitOccurrence, Subtask, Task
from scheduler.seed.seeder import seed
from scheduler.services import decisions as decisions_service
from scheduler.services.actor import ActorContext


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_decisions_screen_returns_grouped_shape(client: TestClient) -> None:
    response = client.get("/api/v1/decisions")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["flags"] == []
    assert body["counts"] == {"overload": 0, "needs_fields": 0, "blocked": 0, "prayer": 0}
    assert body["import_batches_pending"] == 0
    assert body["agent_proposals_pending"] == 0


def test_day_override_is_listed_deleted_and_restored_by_undo(client: TestClient) -> None:
    day = date(2026, 12, 14)
    created = client.put(
        f"/api/v1/day-overrides/{day.isoformat()}",
        json={"latest_block_end": "21:30:00", "reason": "Make time"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["override"]["latest_block_end"] == "21:30:00"

    listed = client.get(
        "/api/v1/day-overrides", params={"from": day.isoformat(), "to": day.isoformat()}
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["items"]) == 1

    deleted = client.delete(f"/api/v1/day-overrides/{day.isoformat()}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    undone = client.post(f"/api/v1/undo/{deleted.json()['undo']['token']}")
    assert undone.status_code == 200, undone.text
    restored = client.get(
        "/api/v1/day-overrides", params={"from": day.isoformat(), "to": day.isoformat()}
    )
    assert restored.json()["items"][0]["latest_block_end"] == "21:30:00"


def test_a4_lever_previews_compare_each_counterfactual(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    day = date(2026, 11, 27)
    instant = at("2026-11-27 05:00")
    settings = engine_settings(
        planning_window_days=14,
        buffers_by_effort={"high": 0, "medium": 0, "low": 0},
    )
    day_rules = dict(settings.day_rules)
    day_rules[5] = DayFrameRule(
        weekday=5,
        office=None,
        earliest_block=at("2026-11-27 07:00").time(),
        latest_block_end=at("2026-11-27 11:00").time(),
    )
    settings = replace(settings, day_rules=day_rules)
    task_id = UUID(int=991)
    habit_id = UUID(int=992)
    occurrence_id = UUID(int=993)
    builder = InputBuilder(now=instant, engine_settings=settings)
    builder.meeting(at("2026-11-27 05:00"), at("2026-11-27 07:00"))
    builder.habit(
        id=habit_id,
        name="Reading",
        weekdays=frozenset({5}),
        ideal_min=180,
        min_min=60,
        not_before=at("2026-11-27 07:00").time(),
        not_after=at("2026-11-27 10:00").time(),
        ideal_time=at("2026-11-27 07:00").time(),
        compressible=True,
        occurrences={day: OccurrenceIn(day, "scheduled", occurrence_id)},
    )
    builder.task(
        id=task_id,
        title="Study",
        remaining_min=210,
        priority_rank=3,
        deadline=at("2026-11-27 11:30"),
        effort_key="low",
        split_behaviour="subtasks",
        unit_minutes=(30, 30, 30, 30, 30, 30, 30),
    )
    plan_input = builder.build()
    monkeypatch.setattr(decisions_service, "now", lambda: instant)
    monkeypatch.setattr(
        decisions_service.snapshot,
        "build",
        lambda _session, _instant, released=(): (plan_input, []),
    )
    task = Task(
        id=task_id,
        user_id=OWNER_ID,
        title="Study",
        est_min=210,
        priority_key="high",
        deadline=at("2026-11-27 11:30"),
        effort_key="low",
        split_key="subtasks",
        min_chunk_min=30,
        state="scheduled",
        created_by="user",
        updated_by="user",
    )
    db_session.add(task)
    db_session.flush()
    db_session.add_all(
        Subtask(task_id=task_id, name=f"Unit {index}", weight_min=30, sort=index)
        for index in range(7)
    )
    db_session.add(
        Habit(
            id=habit_id,
            user_id=OWNER_ID,
            name="Reading",
            weekdays=[5],
            ideal_min=180,
            min_min=60,
            not_before=at("2026-11-27 07:00").time(),
            not_after=at("2026-11-27 10:00").time(),
            ideal_time=at("2026-11-27 07:00").time(),
            priority_key="normal",
            compressible=True,
            active_from=day,
            created_by="user",
            updated_by="user",
        )
    )
    db_session.add(
        HabitOccurrence(id=occurrence_id, habit_id=habit_id, date=day, state="scheduled")
    )
    db_session.commit()

    response = client.get(f"/api/v1/decisions/{task_id}/levers")
    assert response.status_code == 200, response.text
    candidates = response.json()["levers"]
    by_lever = {item["lever"]: item for item in candidates}
    assert {"push_deadline", "skip_habit", "make_time", "reduce_task"} <= set(by_lever)
    assert by_lever["skip_habit"]["clears_flag"] is True
    assert by_lever["make_time"]["clears_flag"] is True
    assert by_lever["reduce_task"]["clears_flag"] is True

    pushed = client.post(
        f"/api/v1/decisions/{task_id}/lever",
        json={"lever": "push_deadline", "params": by_lever["push_deadline"]["params"]},
    )
    assert pushed.status_code == 200, pushed.text
    assert pushed.json()["undo"]
    assert client.post(f"/api/v1/undo/{pushed.json()['undo']['token']}").status_code == 200

    extended = client.post(
        f"/api/v1/decisions/{task_id}/lever",
        json={"lever": "make_time", "params": by_lever["make_time"]["params"]},
    )
    assert extended.status_code == 200, extended.text
    assert extended.json()["undo"]
    assert client.post(f"/api/v1/undo/{extended.json()['undo']['token']}").status_code == 200

    monkeypatch.setattr("scheduler.services.habits.now", lambda: instant)
    monkeypatch.setattr("scheduler.services.habits._skip_payoff", lambda *_args: None)
    skipped = client.post(
        f"/api/v1/decisions/{task_id}/lever",
        json={"lever": "skip_habit", "params": by_lever["skip_habit"]["params"]},
    )
    assert skipped.status_code == 200, skipped.text
    assert (
        db_session.scalar(select(HabitOccurrence.state).where(HabitOccurrence.habit_id == habit_id))
        == "skipped"
    )

    reduced = client.post(
        f"/api/v1/decisions/{task_id}/lever",
        json={"lever": "reduce_task", "params": by_lever["reduce_task"]["params"]},
    )
    assert reduced.status_code == 200, reduced.text
    assert reduced.json()["undo"]
    undone = client.post(f"/api/v1/undo/{reduced.json()['undo']['token']}")
    assert undone.status_code == 200, undone.text
    db_session.expire_all()
    assert db_session.scalar(select(Task.est_min).where(Task.id == task_id)) == 210
