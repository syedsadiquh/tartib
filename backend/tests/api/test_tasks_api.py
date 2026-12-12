"""BE-07 task capture: validation, inference, gates, filters and counters."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.models import OWNER_ID, Calendar, Task, VocabItem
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


@pytest.fixture()
def calendar_id(db_engine) -> str:
    with sessionmaker(db_engine)() as session:
        row = Calendar(
            user_id=OWNER_ID,
            google_calendar_id="primary",
            summary="Tartib",
            color="#1d76db",
            access_role="owner",
            writable=True,
        )
        session.add(row)
        session.commit()
        return str(row.id)


def _create(client: TestClient, **payload) -> dict:
    response = client.post("/api/v1/tasks", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_capture_with_only_a_title_reports_every_gate(client: TestClient) -> None:
    task = _create(client, title="  Book dentist  ")

    assert task["title"] == "Book dentist"
    assert task["est_min"] is None
    assert task["split_key"] == "auto"
    assert task["effort_key"] == "medium"
    assert task["min_chunk_min"] == 30
    assert task["state"] == "inbox"
    assert task["source"] == "manual"
    assert task["created_by"] == "user"
    assert task["is_ai"] is False
    assert task["gates"] == ["missing_estimate", "missing_priority", "missing_calendar"]
    assert task["placements"] == []


def test_estimate_must_sit_on_the_slot_grid(client: TestClient) -> None:
    response = client.post("/api/v1/tasks", json={"title": "Write notes", "est_min": 47})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "NOT_ON_GRID"
    assert error["details"]["nearest"] == [45, 50]


def test_unknown_vocabulary_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/tasks", json={"title": "Taxes", "priority_key": "urgent-ish"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_VOCAB"
    assert response.json()["error"]["details"]["field"] == "priority_key"


def test_subtasks_set_and_must_match_the_estimate(client: TestClient) -> None:
    derived = _create(
        client,
        title="Study chapter",
        subtasks=[
            {"name": "Read", "weight_min": 20},
            {"name": "Summarise", "weight_min": 25},
        ],
    )
    assert derived["est_min"] == 45
    assert [item["weight_min"] for item in derived["subtasks"]] == [20, 25]

    mismatch = client.post(
        "/api/v1/tasks",
        json={
            "title": "Practice",
            "est_min": 60,
            "subtasks": [{"name": "Drills", "weight_min": 30}],
        },
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "SUBTASK_WEIGHTS_MISMATCH"


def test_subject_default_calendar_is_inferred_but_never_guessed(
    client: TestClient, db_engine, calendar_id: str
) -> None:
    with sessionmaker(db_engine)() as session:
        subject = session.scalar(select(VocabItem).where(VocabItem.key == "cybersec"))
        assert subject is not None
        subject.meta = {**subject.meta, "default_calendar_id": calendar_id}
        session.commit()

    inferred = _create(client, title="HTB box", subject_key="cybersec", est_min=60)
    assert inferred["calendar_id"] == calendar_id
    assert inferred["calendar_inferred"] is True
    assert "missing_calendar" not in inferred["gates"]

    plain = _create(client, title="Read paper", subject_key="arabic", est_min=30)
    assert plain["calendar_id"] is None
    assert plain["calendar_inferred"] is False
    assert "missing_calendar" in plain["gates"]


def test_dependencies_must_exist_and_incomplete_ones_gate(client: TestClient) -> None:
    missing = client.post(
        "/api/v1/tasks",
        json={
            "title": "Deploy",
            "est_min": 30,
            "depends_on": ["11111111-1111-1111-1111-111111111111"],
        },
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "UNKNOWN_DEPENDENCY"

    first = _create(client, title="Write migration", est_min=30)
    second = _create(client, title="Run migration", est_min=30, depends_on=[first["id"]])
    assert second["depends_on"] == [
        {"id": first["id"], "title": "Write migration", "state": "inbox", "fully_placed": False}
    ]
    assert "dependency_incomplete" in second["gates"]


def test_deferred_tasks_report_the_deferred_gate(client: TestClient) -> None:
    future = (now().date() + timedelta(days=3)).isoformat()
    task = _create(client, title="Renew passport", est_min=30, deferred_until=future)

    assert task["deferred_until"] == future
    assert "deferred" in task["gates"]


def test_agent_creations_are_marked_and_counted(client: TestClient) -> None:
    client.app.dependency_overrides[get_actor] = lambda: ActorContext(
        "agent:planner", token_id=None
    )
    task = _create(client, title="Draft status update", est_min=30)

    assert task["created_by"] == "agent:planner"
    assert task["is_ai"] is True

    client.app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    listed = client.get("/api/v1/tasks").json()
    assert listed["counts"]["by_agent"] == 1
    assert listed["counts"]["all"] == 1
    assert listed["counts"]["inbox"] == 1


def test_list_filters_sorting_and_counters(client: TestClient, db_engine) -> None:
    _create(client, title="Alpha report", est_min=30, state="backlog")
    overdue = _create(client, title="Beta invoice", est_min=30)
    with sessionmaker(db_engine)() as session:
        row = session.get(Task, UUID(overdue["id"]))
        assert row is not None
        row.deadline = now() - timedelta(hours=2)
        session.commit()

    alpha = client.get("/api/v1/tasks", params={"q": "alpha"}).json()
    assert [item["title"] for item in alpha["items"]] == ["Alpha report"]
    assert alpha["counts"]["all"] == 2

    backlog = client.get("/api/v1/tasks", params={"state": "backlog"}).json()
    assert [item["title"] for item in backlog["items"]] == ["Alpha report"]
    assert backlog["counts"]["overdue"] == 1
    assert backlog["counts"]["backlog"] == 1

    sorted_by_created = client.get("/api/v1/tasks", params={"sort": "created"}).json()
    assert sorted_by_created["items"][0]["title"] == "Beta invoice"


def test_archived_and_old_done_tasks_stay_out_of_the_default_list(
    client: TestClient, db_engine
) -> None:
    visible = _create(client, title="Fresh", est_min=30)
    with sessionmaker(db_engine)() as session:
        session.add(
            Task(
                user_id=OWNER_ID,
                title="Archived",
                split_key="auto",
                state="inbox",
                created_by="user",
                updated_by="user",
                archived_at=now(),
            )
        )
        session.add(
            Task(
                user_id=OWNER_ID,
                title="Old done",
                split_key="auto",
                state="done",
                created_by="user",
                updated_by="user",
                completed_at=now() - timedelta(days=9),
            )
        )
        session.commit()

    listed = client.get("/api/v1/tasks").json()
    assert [item["title"] for item in listed["items"]] == ["Fresh"]
    assert visible["id"] in str(listed)


def test_get_and_missing_task(client: TestClient) -> None:
    task = _create(client, title="One", est_min=30)
    fetched = client.get(f"/api/v1/tasks/{task['id']}")

    assert fetched.status_code == 200
    assert fetched.json()["id"] == task["id"]
    missing = client.get("/api/v1/tasks/11111111-1111-1111-1111-111111111111")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TASK_NOT_FOUND"


def test_swagger_documents_task_operations(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()

    assert schema["paths"]["/api/v1/tasks"]["post"]["summary"] == "Create a task"
    assert schema["paths"]["/api/v1/tasks"]["get"]["summary"] == "List tasks"
    assert "TaskOut" in schema["components"]["schemas"]
    assert "422" in schema["paths"]["/api/v1/tasks"]["post"]["responses"]
