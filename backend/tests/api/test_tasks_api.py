"""BE-07 task capture: validation, inference, gates, filters and counters."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.models import OWNER_ID, Calendar, Job, Placement, Task, VocabItem
from scheduler.seed.defaults import DEFAULT_TIMEZONE
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

TZ = ZoneInfo(DEFAULT_TIMEZONE)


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
    future = (now().astimezone(TZ).date() + timedelta(days=3)).isoformat()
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
    assert schema["paths"]["/api/v1/tasks/{task_id}"]["patch"]["summary"] == "Edit a task"
    assert schema["paths"]["/api/v1/tasks/{task_id}"]["delete"]["summary"] == "Delete a task"
    assert "TaskOut" in schema["components"]["schemas"]
    assert "TaskDeleteOut" in schema["components"]["schemas"]
    assert "422" in schema["paths"]["/api/v1/tasks"]["post"]["responses"]


def test_patch_applies_only_the_sent_fields(client: TestClient) -> None:
    task = _create(client, title="Draft memo", est_min=60, notes="first pass")

    edited = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"title": "  Final memo ", "priority_key": "high"}
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["title"] == "Final memo"
    assert body["priority_key"] == "high"
    assert body["notes"] == "first pass"
    assert body["est_min"] == 60
    assert body["updated_by"] == "user"
    assert "missing_priority" not in body["gates"]
    assert body["gates"] == ["missing_calendar"]

    cleared = client.patch(f"/api/v1/tasks/{task['id']}", json={"priority_key": None})
    assert cleared.status_code == 200
    assert cleared.json()["priority_key"] is None
    assert "missing_priority" in cleared.json()["gates"]


def test_patch_rejects_an_empty_body_and_missing_task(client: TestClient) -> None:
    task = _create(client, title="One", est_min=30)

    empty = client.patch(f"/api/v1/tasks/{task['id']}", json={})
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "EMPTY_PATCH"

    missing = client.patch(
        "/api/v1/tasks/11111111-1111-1111-1111-111111111111", json={"title": "Nope"}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TASK_NOT_FOUND"


def test_patch_validates_vocabulary_and_the_grid(client: TestClient) -> None:
    task = _create(client, title="Two", est_min=30)

    vocab = client.patch(f"/api/v1/tasks/{task['id']}", json={"effort_key": "extreme"})
    assert vocab.status_code == 422
    assert vocab.json()["error"]["code"] == "UNKNOWN_VOCAB"

    grid = client.patch(f"/api/v1/tasks/{task['id']}", json={"est_min": 47})
    assert grid.status_code == 422
    assert grid.json()["error"]["details"]["nearest"] == [45, 50]


def test_patch_replaces_subtasks_and_keeps_ids(client: TestClient) -> None:
    task = _create(
        client,
        title="Study",
        subtasks=[
            {"name": "Read", "weight_min": 20},
            {"name": "Summarise", "weight_min": 25},
        ],
    )
    first, second = task["subtasks"][0]["id"], task["subtasks"][1]["id"]

    replaced = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={
            "subtasks": [
                {"id": first, "name": "Read twice", "weight_min": 30},
                {"name": "Recall", "weight_min": 15},
            ]
        },
    )
    assert replaced.status_code == 200, replaced.text
    body = replaced.json()
    assert [item["name"] for item in body["subtasks"]] == ["Read twice", "Recall"]
    assert body["subtasks"][0]["id"] == first
    assert second not in [item["id"] for item in body["subtasks"]]
    assert body["est_min"] == 45

    unknown = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"subtasks": [{"id": second, "name": "Ghost", "weight_min": 45}]},
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "UNKNOWN_SUBTASK"


def test_patch_estimate_must_still_match_subtask_weights(client: TestClient) -> None:
    task = _create(
        client,
        title="Split",
        subtasks=[{"name": "A", "weight_min": 20}, {"name": "B", "weight_min": 25}],
    )

    mismatch = client.patch(f"/api/v1/tasks/{task['id']}", json={"est_min": 60})
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "SUBTASK_WEIGHTS_MISMATCH"


def test_patch_rejects_a_dependency_cycle(client: TestClient) -> None:
    first = _create(client, title="First", est_min=30)
    second = _create(client, title="Second", est_min=30, depends_on=[first["id"]])

    cycle = client.patch(f"/api/v1/tasks/{first['id']}", json={"depends_on": [second["id"]]})
    assert cycle.status_code == 422
    assert cycle.json()["error"]["code"] == "DEPENDENCY_CYCLE"

    self_cycle = client.patch(f"/api/v1/tasks/{first['id']}", json={"depends_on": [first["id"]]})
    assert self_cycle.status_code == 422
    assert self_cycle.json()["error"]["code"] == "DEPENDENCY_CYCLE"


def test_patch_state_machine_allows_only_inbox_and_backlog(client: TestClient, db_engine) -> None:
    task = _create(client, title="Bucket", est_min=30)

    moved = client.patch(f"/api/v1/tasks/{task['id']}", json={"state": "backlog"})
    assert moved.status_code == 200
    assert moved.json()["state"] == "backlog"
    back = client.patch(f"/api/v1/tasks/{task['id']}", json={"state": "inbox"})
    assert back.status_code == 200
    assert back.json()["state"] == "inbox"

    with sessionmaker(db_engine)() as session:
        row = session.get(Task, UUID(task["id"]))
        assert row is not None
        row.state = "scheduled"
        session.commit()
    blocked = client.patch(f"/api/v1/tasks/{task['id']}", json={"state": "backlog"})
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "INVALID_TRANSITION"


def test_delete_is_soft_and_undoable(client: TestClient) -> None:
    task = _create(client, title="Old idea", est_min=30)

    deleted = client.delete(f"/api/v1/tasks/{task['id']}")
    assert deleted.status_code == 200, deleted.text
    body = deleted.json()
    assert body["task_id"] == task["id"]
    assert body["undo"]["label"] == "Deleted 'Old idea'"
    assert client.get(f"/api/v1/tasks/{task['id']}").status_code == 404
    assert client.get("/api/v1/tasks").json()["counts"]["all"] == 0

    restored = client.post(f"/api/v1/undo/{body['undo']['token']}")
    assert restored.status_code == 200, restored.text
    assert client.get(f"/api/v1/tasks/{task['id']}").status_code == 200


def test_only_the_user_may_delete(client: TestClient) -> None:
    task = _create(client, title="Keep", est_min=30)
    client.app.dependency_overrides[get_actor] = lambda: ActorContext("agent:planner")

    forbidden = client.delete(f"/api/v1/tasks/{task['id']}")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN_ACTOR"

    client.app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    assert client.get(f"/api/v1/tasks/{task['id']}").status_code == 200


def test_toggling_a_subtask_moves_remaining_proportionally(client: TestClient) -> None:
    task = _create(
        client,
        title="Study chapter",
        subtasks=[{"name": "Read", "weight_min": 20}, {"name": "Summarise", "weight_min": 25}],
    )
    first, second = task["subtasks"][0]["id"], task["subtasks"][1]["id"]
    assert (task["logged_min"], task["remaining_min"]) == (0, 45)

    ticked = client.post(f"/api/v1/tasks/{task['id']}/subtasks/{first}/toggle")
    assert ticked.status_code == 200, ticked.text
    body = ticked.json()
    assert body["task"]["logged_min"] == 20
    assert body["task"]["remaining_min"] == 25
    assert body["task"]["subtasks"][0]["done"] is True
    assert body["undo"]["label"] == "Ticked 'Read'"

    done = client.post(f"/api/v1/tasks/{task['id']}/subtasks/{second}/toggle")
    assert done.json()["task"]["logged_min"] == 45
    assert done.json()["task"]["remaining_min"] == 0

    unticked = client.post(f"/api/v1/tasks/{task['id']}/subtasks/{first}/toggle")
    assert unticked.json()["task"]["logged_min"] == 25
    assert unticked.json()["task"]["remaining_min"] == 20


def test_subtask_toggle_undo_restores_the_minutes(client: TestClient) -> None:
    task = _create(client, title="Drill", subtasks=[{"name": "Reps", "weight_min": 30}])
    subtask = task["subtasks"][0]["id"]

    toggled = client.post(f"/api/v1/tasks/{task['id']}/subtasks/{subtask}/toggle").json()
    assert toggled["task"]["logged_min"] == 30

    undone = client.post(f"/api/v1/undo/{toggled['undo']['token']}")
    assert undone.status_code == 200, undone.text
    restored = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert restored["logged_min"] == 0
    assert restored["remaining_min"] == 30
    assert restored["subtasks"][0]["done"] is False


def test_toggle_rejects_foreign_and_dropped_subtasks(client: TestClient) -> None:
    owner = _create(client, title="Owner", subtasks=[{"name": "A", "weight_min": 30}])
    other = _create(client, title="Other", subtasks=[{"name": "B", "weight_min": 30}])

    foreign = client.post(
        f"/api/v1/tasks/{owner['id']}/subtasks/{other['subtasks'][0]['id']}/toggle"
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "SUBTASK_NOT_FOUND"

    dropped = client.patch(
        f"/api/v1/tasks/{owner['id']}",
        json={
            "subtasks": [
                {"id": owner["subtasks"][0]["id"], "name": "A", "weight_min": 30, "dropped": True}
            ],
        },
    )
    assert dropped.status_code == 200, dropped.text
    refused = client.post(
        f"/api/v1/tasks/{owner['id']}/subtasks/{owner['subtasks'][0]['id']}/toggle"
    )
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "SUBTASK_DROPPED"


def test_swagger_documents_the_subtask_toggle(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()

    operation = schema["paths"]["/api/v1/tasks/{task_id}/subtasks/{subtask_id}/toggle"]["post"]
    assert operation["summary"] == "Tick or untick a subtask"
    assert "SubtaskToggleOut" in schema["components"]["schemas"]


def test_progress_logs_minutes_and_leaves_a_partial_task(client: TestClient) -> None:
    task = _create(client, title="Write chapter", est_min=90)
    assert task["remaining_min"] == 90

    logged = client.post(f"/api/v1/tasks/{task['id']}/progress", json={"minutes": 45})
    assert logged.status_code == 200, logged.text
    body = logged.json()
    assert body["task"]["logged_min"] == 45
    assert body["task"]["remaining_min"] == 45
    assert body["task"]["state"] == "partial"
    assert body["undo"]["label"] == "Logged progress"

    undone = client.post(f"/api/v1/undo/{body['undo']['token']}")
    assert undone.status_code == 200, undone.text
    restored = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert restored["logged_min"] == 0
    assert restored["state"] == "inbox"


def test_progress_can_finish_a_task(client: TestClient) -> None:
    task = _create(client, title="File taxes", est_min=60)

    finished = client.post(f"/api/v1/tasks/{task['id']}/progress", json={"minutes": 60})
    body = finished.json()["task"]
    assert body["state"] == "done"
    assert body["logged_min"] == 60
    assert body["remaining_min"] == 0
    assert body["completed_at"] is not None

    estimate_free = _create(client, title="Call bank")
    forced = client.post(f"/api/v1/tasks/{estimate_free['id']}/progress", json={"done": True})
    assert forced.status_code == 200, forced.text
    assert forced.json()["task"]["state"] == "done"
    assert forced.json()["task"]["remaining_min"] is None


def test_progress_ticks_subtasks_in_one_call(client: TestClient) -> None:
    task = _create(
        client,
        title="Study",
        subtasks=[{"name": "Read", "weight_min": 20}, {"name": "Summarise", "weight_min": 25}],
    )
    first, second = task["subtasks"][0]["id"], task["subtasks"][1]["id"]

    ticked = client.post(
        f"/api/v1/tasks/{task['id']}/progress", json={"subtask_ids": [first, second]}
    )
    assert ticked.status_code == 200, ticked.text
    body = ticked.json()["task"]
    assert [item["done"] for item in body["subtasks"]] == [True, True]
    assert body["logged_min"] == 45
    assert body["state"] == "done"

    undone = client.post(f"/api/v1/undo/{ticked.json()['undo']['token']}").json()
    assert undone["undone"] is True
    restored = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert restored["logged_min"] == 0
    assert [item["done"] for item in restored["subtasks"]] == [False, False]
    assert restored["state"] == "inbox"


def test_progress_rejects_zero_or_two_forms(client: TestClient) -> None:
    task = _create(client, title="One", est_min=30)

    empty = client.post(f"/api/v1/tasks/{task['id']}/progress", json={})
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "VALIDATION_ERROR"

    both = client.post(f"/api/v1/tasks/{task['id']}/progress", json={"minutes": 10, "done": True})
    assert both.status_code == 400


def test_progress_marks_in_progress_while_a_block_runs(
    client: TestClient, db_engine, calendar_id: str
) -> None:
    task = _create(client, title="Deep work", est_min=90)
    current = now()
    with sessionmaker(db_engine)() as session:
        session.add(
            Placement(
                user_id=OWNER_ID,
                ref_type="task",
                ref_id=UUID(task["id"]),
                kind="task_chunk",
                local_date=current.date(),
                start_at=current - timedelta(minutes=10),
                end_at=current + timedelta(minutes=20),
                calendar_id=UUID(calendar_id),
                owner="engine",
                created_by="user",
                updated_by="user",
            )
        )
        session.commit()

    logged = client.post(f"/api/v1/tasks/{task['id']}/progress", json={"minutes": 10})
    assert logged.status_code == 200, logged.text
    assert logged.json()["task"]["state"] == "in_progress"


def test_defer_keeps_the_deadline_unless_asked(client: TestClient) -> None:
    deadline = (now() + timedelta(days=10)).replace(microsecond=0).isoformat()
    task = _create(client, title="Renew visa", est_min=60, deadline=deadline)
    until = (now() + timedelta(days=2)).date()

    deferred = client.post(f"/api/v1/tasks/{task['id']}/defer", json={"until": until.isoformat()})
    assert deferred.status_code == 200, deferred.text
    body = deferred.json()["task"]
    assert body["deferred_until"] == until.isoformat()
    assert body["deadline"].replace("+00:00", "Z") == deadline.replace("+00:00", "Z")
    assert "deferred" in body["gates"]
    assert deferred.json()["plan_run_id"] is None

    moved = client.post(
        f"/api/v1/tasks/{task['id']}/defer",
        json={"until": until.isoformat(), "move_deadline": True},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["task"]["deadline"] > body["deadline"]

    undone = client.post(f"/api/v1/undo/{moved.json()['undo']['token']}")
    assert undone.status_code == 200, undone.text
    restored = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert restored["deferred_until"] == until.isoformat()
    assert restored["deadline"] == body["deadline"]


def test_defer_rejects_the_past_and_can_skip_the_debounce(client: TestClient, db_engine) -> None:
    task = _create(client, title="Later", est_min=30)
    yesterday = (now().astimezone(TZ) - timedelta(days=1)).date()

    past = client.post(f"/api/v1/tasks/{task['id']}/defer", json={"until": yesterday.isoformat()})
    assert past.status_code == 422
    assert past.json()["error"]["code"] == "DEFER_IN_PAST"

    today = now().astimezone(TZ).date()
    immediate = client.post(
        f"/api/v1/tasks/{task['id']}/defer",
        json={"until": today.isoformat(), "replan_now": True},
    )
    assert immediate.status_code == 200, immediate.text
    with sessionmaker(db_engine)() as session:
        job = session.scalar(select(Job).where(Job.dedupe_key == "replan"))
        assert job is not None
        assert job.run_after <= now() + timedelta(seconds=1)


def test_state_endpoint_follows_the_transition_table(client: TestClient) -> None:
    task = _create(client, title="Old plan", est_min=30)

    done = client.post(f"/api/v1/tasks/{task['id']}/state", json={"state": "done"})
    assert done.status_code == 200, done.text
    assert done.json()["task"]["state"] == "done"
    assert done.json()["task"]["completed_at"] is not None

    carried_back = client.post(f"/api/v1/tasks/{task['id']}/state", json={"state": "backlog"})
    assert carried_back.status_code == 422
    assert carried_back.json()["error"]["code"] == "INVALID_TRANSITION"

    undone = client.post(f"/api/v1/undo/{done.json()['undo']['token']}")
    assert undone.status_code == 200, undone.text
    restored = client.get(f"/api/v1/tasks/{task['id']}").json()
    assert restored["state"] == "inbox"
    assert restored["completed_at"] is None

    skipped = client.post(f"/api/v1/tasks/{task['id']}/state", json={"state": "skipped"})
    assert skipped.status_code == 200
    revived = client.post(f"/api/v1/tasks/{task['id']}/state", json={"state": "inbox"})
    assert revived.status_code == 200
    assert revived.json()["task"]["state"] == "inbox"


def test_swagger_documents_the_task_actions(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()

    for action, summary in (
        ("progress", "Log progress"),
        ("defer", "Defer a task"),
        ("state", "Change a task's state"),
    ):
        operation = schema["paths"][f"/api/v1/tasks/{{task_id}}/{action}"]["post"]
        assert operation["summary"] == summary
    assert "TaskActionOut" in schema["components"]["schemas"]
    assert "ProgressIn" in schema["components"]["schemas"]
