"""BE-13 snapshot, proposal and plan history endpoints."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.integrations.google.fake import reset_fake_calendar_port
from scheduler.integrations.google.port import CalendarInfo
from scheduler.models import OWNER_ID, Calendar, Placement, PlanRun, Task
from scheduler.seed.seeder import seed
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


def test_manual_run_is_a_dry_run_and_current_is_versioned(
    client: TestClient, db_session: Session
) -> None:
    assert client.get("/api/v1/plan/current").status_code == 204

    first = client.post("/api/v1/plan/run", json={})
    assert first.status_code == 200, first.text
    first_out = first.json()
    assert first_out["status"] == "proposed", first_out.get("error")
    assert any(flag["code"] == "CALENDAR_UNROUTED" for flag in first_out["flags"])
    assert first_out["changes"] == []
    assert db_session.scalars(select(Placement)).all() == []

    current = client.get("/api/v1/plan/current")
    assert current.status_code == 200
    assert current.json()["id"] == first_out["id"]

    second = client.post("/api/v1/plan/run", json={"drop_hints": True})
    assert second.status_code == 200, second.text
    assert client.get("/api/v1/plan/runs").status_code == 200

    rows = db_session.scalars(select(PlanRun).order_by(PlanRun.started_at, PlanRun.id)).all()
    assert len(rows) == 2
    assert rows[0].status == "superseded"
    assert rows[1].status == "empty"


def test_reject_requires_an_existing_proposed_run(client: TestClient) -> None:
    missing = client.post(
        "/api/v1/plan/reject",
        json={"plan_run_id": str(UUID(int=1)), "change_ids": ["missing"]},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "PLAN_NOT_FOUND"


def _apply_fixture(db_session: Session) -> tuple[PlanRun, Task, Calendar]:
    calendar = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="tasks-test",
        summary="Tasks",
        color="#abc",
        access_role="owner",
        writable=True,
        enabled=True,
    )
    db_session.add(calendar)
    db_session.flush()
    task = Task(
        user_id=OWNER_ID,
        title="Read a chapter",
        est_min=60,
        priority_key="normal",
        split_key="atomic",
        calendar_id=calendar.id,
        min_chunk_min=30,
        created_by="user",
        updated_by="user",
    )
    db_session.add(task)
    db_session.flush()
    change = {
        "id": "create-test-change",
        "kind": "create",
        "group_key": "task:read-chapter",
        "ref_type": "task",
        "ref_id": str(task.id),
        "placement_id": None,
        "block_kind": "task_chunk",
        "title": task.title,
        "from_interval": None,
        "to_interval": {
            "start": "2026-12-14T10:00:00+05:30",
            "end": "2026-12-14T10:30:00+05:30",
        },
        "cross_day": False,
        "delta_min": 30,
        "rule": "TASK_PLACED",
        "reason": "fits a free slot",
        "why": ["fits a free slot"],
        "classification": "ask",
        "requires": [],
        "meta": {"chunk_index": 1, "chunk_count": 1},
    }
    second = {
        **change,
        "id": "second-change",
        "group_key": "task:second",
        "title": "Second task",
        "to_interval": {
            "start": "2026-12-14T11:00:00+05:30",
            "end": "2026-12-14T11:30:00+05:30",
        },
    }
    run = PlanRun(
        user_id=OWNER_ID,
        trigger="manual",
        status="proposed",
        input_hash="test",
        changes=[change, second],
        flags=[],
        summary={"create": 2, "move": 0, "resize": 0, "delete": 0, "safe": 0, "ask": 2, "flags": 0},
        requested_by="user",
    )
    db_session.add(run)
    db_session.flush()
    return run, task, calendar


def test_apply_plan_creates_owned_event_and_partial_state(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, task, calendar = _apply_fixture(db_session)
    db_session.commit()
    port = reset_fake_calendar_port([CalendarInfo("tasks-test", "Tasks", None, "owner")], tz=UTC)
    monkeypatch.setattr("scheduler.services.apply.get_calendar_port", lambda _session: port)

    response = client.post(
        "/api/v1/plan/apply",
        json={"plan_run_id": str(run.id), "accept": ["create-test-change"], "confirm": True},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "proposed"
    assert [change["id"] for change in response.json()["changes"]] == ["second-change"]
    placement = db_session.scalar(select(Placement).where(Placement.ref_id == task.id))
    assert placement is not None
    assert placement.google_event_id is not None
    assert placement.calendar_id == calendar.id
    event = port.event(calendar.google_calendar_id, placement.google_event_id)
    assert event is not None and event.private["sch_pid"] == str(placement.id)

    second_response = client.post(
        "/api/v1/plan/apply",
        json={"plan_run_id": str(run.id), "accept": ["second-change"], "confirm": True},
    )
    assert second_response.status_code == 200, second_response.text
    assert second_response.json()["status"] == "applied"


def test_apply_rejects_missing_requires(client: TestClient, db_session: Session) -> None:
    run, _task, _calendar = _apply_fixture(db_session)
    changes = [dict(change) for change in run.changes]
    changes[0]["requires"] = ["required-change"]
    run.changes = changes
    db_session.commit()

    response = client.post(
        "/api/v1/plan/apply",
        json={"plan_run_id": str(run.id), "accept": ["create-test-change"], "confirm": True},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT_REQUIRES"


def test_auto_apply_accepts_only_safe_changes(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, task, calendar = _apply_fixture(db_session)
    changes = [dict(change) for change in run.changes]
    changes[0]["classification"] = "safe"
    changes[1]["classification"] = "ask"
    run.changes = changes
    port = reset_fake_calendar_port([CalendarInfo("tasks-test", "Tasks", None, "owner")])
    monkeypatch.setattr("scheduler.services.apply.get_calendar_port", lambda _session: port)

    from scheduler.services.apply import auto_apply

    result = auto_apply(db_session, run.id)

    assert result is not None
    assert result.auto_applied_count == 1
    assert result.status == "proposed"
    placement = db_session.scalar(select(Placement).where(Placement.ref_id == task.id))
    assert placement is not None
    assert placement.created_by == "engine"
    assert placement.created_auto_approved is True
    assert [item.id for item in result.changes] == ["second-change"]


def test_apply_rolls_back_provider_writes_when_later_op_fails(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, _task, calendar = _apply_fixture(db_session)
    db_session.commit()
    port = reset_fake_calendar_port([CalendarInfo("tasks-test", "Tasks", None, "owner")])

    class FailsSecondInsert:
        calls = 0

        def insert_event(self, calendar_id, event):
            self.calls += 1
            if self.calls == 2:
                port.fail_next(2, "insert_event")
            return port.insert_event(calendar_id, event)

        def __getattr__(self, name):
            return getattr(port, name)

    monkeypatch.setattr(
        "scheduler.services.apply.get_calendar_port", lambda _session: FailsSecondInsert()
    )
    response = client.post(
        "/api/v1/plan/apply",
        json={
            "plan_run_id": str(run.id),
            "accept": ["create-test-change", "second-change"],
            "confirm": True,
        },
    )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "CALENDAR_WRITE_FAILED"
    db_session.expire_all()
    assert db_session.scalar(select(PlanRun).where(PlanRun.id == run.id)).status == "failed"
    assert db_session.scalars(select(Placement)).all() == []
    assert all(
        port.event(calendar.google_calendar_id, event_id).status == "cancelled"
        for event_id in ("fake-event-1",)
    )


def test_apply_refuses_a_change_that_overlaps_an_active_placement(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An overlap is a 409 the caller can act on, never an unhandled database error."""
    run, task, calendar = _apply_fixture(db_session)
    # The same interval is already taken by an active placement on the same calendar.
    start = datetime.fromisoformat("2026-12-14T10:00:00+05:30")
    db_session.add(
        Placement(
            user_id=OWNER_ID,
            ref_type="task",
            ref_id=task.id,
            kind="task_chunk",
            local_date=start.date(),
            start_at=start,
            end_at=start + timedelta(minutes=30),
            calendar_id=calendar.id,
            owner="engine",
            pinned=False,
            status="active",
            created_by="engine",
            updated_by="engine",
        )
    )
    db_session.commit()
    port = reset_fake_calendar_port([CalendarInfo("tasks-test", "Tasks", None, "owner")], tz=UTC)
    monkeypatch.setattr("scheduler.services.apply.get_calendar_port", lambda _session: port)

    response = client.post(
        "/api/v1/plan/apply",
        json={"plan_run_id": str(run.id), "accept": ["create-test-change"], "confirm": True},
    )

    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "APPLY_CONFLICT"


def test_apply_may_reuse_an_interval_that_the_same_change_set_deletes(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Moving a block from one task to another is not a conflict: delete first, then insert."""
    run, task, calendar = _apply_fixture(db_session)
    other = Task(
        user_id=OWNER_ID,
        title="Older task",
        est_min=30,
        priority_key="normal",
        split_key="atomic",
        calendar_id=calendar.id,
        min_chunk_min=30,
        created_by="user",
        updated_by="user",
    )
    db_session.add(other)
    db_session.flush()
    start = datetime.fromisoformat("2026-12-14T10:00:00+05:30")
    held = Placement(
        user_id=OWNER_ID,
        ref_type="task",
        ref_id=other.id,
        kind="task_chunk",
        local_date=start.date(),
        start_at=start,
        end_at=start + timedelta(minutes=30),
        calendar_id=calendar.id,
        owner="engine",
        pinned=False,
        status="active",
        created_by="engine",
        updated_by="engine",
    )
    db_session.add(held)
    db_session.flush()
    removal = {
        **run.changes[0],
        "id": "delete-held",
        "kind": "delete",
        "group_key": f"task:{other.id}",
        "ref_id": str(other.id),
        "placement_id": str(held.id),
        "from_interval": {
            "start": "2026-12-14T10:00:00+05:30",
            "end": "2026-12-14T10:30:00+05:30",
        },
        "to_interval": None,
        "delta_min": -30,
        "requires": [],
    }
    run.changes = [removal, run.changes[0]]
    run.summary = {
        "create": 1,
        "move": 0,
        "resize": 0,
        "delete": 1,
        "safe": 0,
        "ask": 2,
        "flags": 0,
    }
    db_session.commit()
    port = reset_fake_calendar_port([CalendarInfo("tasks-test", "Tasks", None, "owner")], tz=UTC)
    monkeypatch.setattr("scheduler.services.apply.get_calendar_port", lambda _session: port)

    response = client.post(
        "/api/v1/plan/apply",
        json={
            "plan_run_id": str(run.id),
            "accept": ["delete-held", "create-test-change"],
            "confirm": True,
        },
    )

    assert response.status_code == 200, response.text
    rows = db_session.scalars(select(Placement).where(Placement.calendar_id == calendar.id)).all()
    assert sorted(row.status for row in rows) == ["active", "removed"]
