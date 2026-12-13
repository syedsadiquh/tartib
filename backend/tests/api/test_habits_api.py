"""BE-10 habit creation, editing, listing and archival."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.models import Habit, HabitOccurrence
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


def _create(client: TestClient, **payload) -> dict:
    body = {"name": "Qur'an", "weekdays": [1, 2, 3, 4, 5], "ideal_min": 30, **payload}
    response = client.post("/api/v1/habits", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_fills_settings_defaults(client: TestClient) -> None:
    habit = _create(client, name="  Qur'an ")

    assert habit["name"] == "Qur'an"
    assert habit["min_min"] == 30
    assert habit["not_before"] == "06:00:00"
    assert habit["not_after"] == "22:00:00"
    assert habit["priority_key"] == "medium"
    assert habit["state"] == "active"
    assert habit["streak_current"] == 0
    assert habit["consecutive_skips"] == 0
    assert habit["skip_warning"] is False
    assert habit["today"]["occurrence_state"] is None
    assert habit["created_by"] == "user"
    assert habit["is_ai"] is False


def test_hard_habit_is_never_compressible(client: TestClient) -> None:
    habit = _create(client, name="Qur'an 15m", ideal_min=15, min_min=15, compressible=True)

    assert habit["is_hard"] is True
    assert habit["compressible"] is False


def test_create_rejects_bad_windows_floors_and_vocabulary(client: TestClient) -> None:
    bad_window = client.post(
        "/api/v1/habits",
        json={
            "name": "Late",
            "weekdays": [1],
            "ideal_min": 30,
            "not_before": "22:00",
            "not_after": "06:00",
        },
    )
    assert bad_window.status_code == 422
    assert bad_window.json()["error"]["code"] == "INVALID_WINDOW"

    bad_floor = client.post(
        "/api/v1/habits",
        json={"name": "Too big", "weekdays": [1], "ideal_min": 30, "min_min": 45},
    )
    assert bad_floor.status_code == 422
    assert bad_floor.json()["error"]["code"] == "MIN_ABOVE_IDEAL"

    bad_vocab = client.post(
        "/api/v1/habits",
        json={"name": "Odd", "weekdays": [1], "ideal_min": 30, "priority_key": "urgent"},
    )
    assert bad_vocab.status_code == 422
    assert bad_vocab.json()["error"]["code"] == "UNKNOWN_VOCAB"

    bad_day = client.post(
        "/api/v1/habits", json={"name": "Eight days", "weekdays": [0, 1], "ideal_min": 30}
    )
    assert bad_day.status_code == 400


def test_patch_merges_and_keeps_the_hard_rule(client: TestClient) -> None:
    habit = _create(client, ideal_min=45, min_min=30, compressible=True)

    edited = client.patch(f"/api/v1/habits/{habit['id']}", json={"name": "Qur'an daily"})
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Qur'an daily"
    assert edited.json()["ideal_min"] == 45

    hardened = client.patch(
        f"/api/v1/habits/{habit['id']}", json={"min_min": 45, "compressible": True}
    )
    assert hardened.status_code == 200, hardened.text
    assert hardened.json()["is_hard"] is True
    assert hardened.json()["compressible"] is False

    bad = client.patch(f"/api/v1/habits/{habit['id']}", json={"ideal_min": 30})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "MIN_ABOVE_IDEAL"


def test_list_groups_by_state_and_include_selects_buckets(client: TestClient, db_engine) -> None:
    first = _create(client, name="Fajr walk", weekdays=[1, 3, 5])
    second = _create(client, name="Arabic", weekdays=[2, 4])
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(second["id"]))
        assert row is not None
        row.state = "ended"
        session.commit()

    default = client.get("/api/v1/habits").json()
    assert [habit["name"] for habit in default["active"]] == ["Fajr walk"]
    assert default["ended"] == []
    assert default["counts"] == {"active": 1, "ended": 1, "archived": 0}

    both = client.get("/api/v1/habits", params={"include": ["active", "ended"]}).json()
    assert [habit["name"] for habit in both["ended"]] == ["Arabic"]
    assert [habit["name"] for habit in both["active"]] == ["Fajr walk"]

    bad = client.get("/api/v1/habits", params={"include": "everything"})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "UNKNOWN_INCLUDE"

    missing = client.get("/api/v1/habits/11111111-1111-1111-1111-111111111111")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "HABIT_NOT_FOUND"

    fetched = client.get(f"/api/v1/habits/{first['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Fajr walk"


def test_delete_needs_confirmation_and_keeps_history(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Reading", ideal_min=60, min_min=60)
    today = now().astimezone(TZ).date()
    with sessionmaker(db_engine)() as session:
        session.add_all(
            [
                HabitOccurrence(
                    habit_id=UUID(habit["id"]),
                    date=today - timedelta(days=7),
                    state="done",
                    actual_min=60,
                ),
                HabitOccurrence(
                    habit_id=UUID(habit["id"]),
                    date=today,
                    state="scheduled",
                ),
                HabitOccurrence(
                    habit_id=UUID(habit["id"]),
                    date=today + timedelta(days=3),
                    state="scheduled",
                ),
            ]
        )
        session.commit()

    refused = client.delete(f"/api/v1/habits/{habit['id']}")
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "CONFIRM_REQUIRED"
    assert "Reading" in error["details"]["consequence"]
    assert "2 scheduled occurrence" in error["details"]["consequence"]

    archived = client.delete(f"/api/v1/habits/{habit['id']}", params={"confirm": "true"})
    assert archived.status_code == 200, archived.text
    body = archived.json()
    assert body["state"] == "archived"
    assert body["archived_at"] is not None

    with sessionmaker(db_engine)() as session:
        rows = session.query(HabitOccurrence).filter_by(habit_id=body["id"]).all()
        assert [(row.date, row.state) for row in rows] == [(today - timedelta(days=7), "done")]
        habit_row = session.get(Habit, UUID(body["id"]))
        assert habit_row is not None

    archived_only = client.get("/api/v1/habits", params={"include": "archived"}).json()
    assert [item["name"] for item in archived_only["archived"]] == ["Reading"]
    assert client.get(f"/api/v1/habits/{habit['id']}").status_code == 200


def test_skip_warning_and_compressions(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Dhikr")
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.consecutive_skips = 2
        session.add(
            HabitOccurrence(
                habit_id=row.id,
                date=now().astimezone(TZ).date(),
                state="done",
                actual_min=20,
                planned_min=30,
                compressed_min=10,
            )
        )
        session.commit()

    fetched = client.get(f"/api/v1/habits/{habit['id']}").json()
    assert fetched["consecutive_skips"] == 2
    assert fetched["skip_warning"] is True
    assert fetched["compressions_this_week"] == 1
    assert fetched["today"]["occurrence_state"] == "done"
    assert fetched["today"]["compressed_min"] == 10


def test_swagger_documents_habits(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()

    assert schema["paths"]["/api/v1/habits"]["post"]["summary"] == "Create a habit"
    assert schema["paths"]["/api/v1/habits"]["get"]["summary"] == "List habits"
    assert schema["paths"]["/api/v1/habits/{habit_id}"]["patch"]["summary"] == "Edit a habit"
    assert schema["paths"]["/api/v1/habits/{habit_id}"]["delete"]["summary"] == "Delete a habit"
    assert "HabitOut" in schema["components"]["schemas"]
    assert "409" in schema["paths"]["/api/v1/habits/{habit_id}"]["delete"]["responses"]
