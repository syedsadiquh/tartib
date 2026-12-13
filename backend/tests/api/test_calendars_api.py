"""IN-03 calendar and routing endpoints (SET-2..4)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, Calendar
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext


@pytest.fixture()
def client(db_engine, db_session: Session) -> Iterator[TestClient]:
    seed(db_session)
    db_session.add_all(
        [
            Calendar(
                user_id=OWNER_ID,
                google_calendar_id="primary",
                summary="Prayers",
                color="#039be5",
                access_role="owner",
            ),
            Calendar(
                user_id=OWNER_ID,
                google_calendar_id="readonly-work",
                summary="Work",
                color="#7986cb",
                access_role="reader",
            ),
        ]
    )
    db_session.commit()
    monkeypatch_wrapper = sessionmaker(db_engine, expire_on_commit=False)
    middleware.SessionLocal = monkeypatch_wrapper  # type: ignore[assignment]
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_list_calendars_returns_flags_and_hides_nothing(client: TestClient) -> None:
    response = client.get("/api/v1/calendars")

    assert response.status_code == 200
    rows = {row["summary"]: row for row in response.json()}
    assert set(rows) == {"Prayers", "Work"}
    assert rows["Work"]["access_role"] == "reader"
    assert rows["Work"]["read_meetings"] is False
    assert rows["Work"]["writable"] is False


def test_patch_routes_a_calendar_and_refuses_a_read_only_write(client: TestClient) -> None:
    listed = {row["summary"]: row for row in client.get("/api/v1/calendars").json()}
    work_id = listed["Work"]["id"]

    denied = client.patch(f"/api/v1/calendars/{work_id}", json={"writable": True})
    assert denied.status_code == 422
    assert denied.json()["error"]["code"] == "CALENDAR_NOT_WRITABLE"

    accepted = client.patch(
        f"/api/v1/calendars/{work_id}",
        json={"read_meetings": True, "treat_as_busy": False, "label": "Job"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["read_meetings"] is True
    assert accepted.json()["treat_as_busy"] is False
    assert accepted.json()["label"] == "Job"

    missing = client.patch(
        "/api/v1/calendars/00000000-0000-0000-0000-000000000001", json={"enabled": False}
    )
    assert missing.status_code == 404


def test_routing_table_lists_kinds_and_subjects(client: TestClient) -> None:
    rows = client.get("/api/v1/calendars/routing").json()

    kinds = [row["kind"] for row in rows]
    assert kinds[:3] == ["prayers", "qada", "habits"]
    subjects = [row for row in rows if row["kind"] == "subject"]
    assert {row["key"] for row in subjects} >= {"cybersec", "sys_design", "arabic"}
    assert all(row["calendar_id"] is None for row in subjects)


def test_calendar_endpoints_are_user_only(client: TestClient) -> None:
    client.app.dependency_overrides[get_actor] = lambda: ActorContext("agent:assistant")

    assert client.get("/api/v1/calendars").status_code == 403
    assert client.get("/api/v1/calendars/routing").status_code == 403
    assert (
        client.patch(
            "/api/v1/calendars/00000000-0000-0000-0000-000000000001", json={"enabled": False}
        ).status_code
        == 403
    )
