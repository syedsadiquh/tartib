"""BE-18 engine-log cursor and activity history API coverage."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, Activity, EngineLog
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


def test_log_cursor_is_stable_and_actor_filter_applies(
    client: TestClient, db_session: Session
) -> None:
    ts = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
    rows = [
        EngineLog(
            user_id=OWNER_ID,
            ts=ts,
            rule="TSK-4",
            category=category,
            title=f"{actor} {index}",
            detail="detail",
            effect={"minutes": index},
            actor=actor,
            auto_approved=index == 0,
        )
        for index, (actor, category) in enumerate(
            [("agent:planner", "placement"), ("agent:importer", "held"), ("user", "release")]
        )
    ]
    entity_id = uuid4()
    db_session.add_all(rows)
    db_session.add(
        Activity(
            user_id=OWNER_ID,
            entity_type="task",
            entity_id=entity_id,
            kind="progress",
            summary="Logged 15 minutes",
            data={"minutes": 15},
            actor="agent:planner",
            auto_approved=True,
        )
    )
    db_session.commit()

    first = client.get("/api/v1/log", params={"actor": "agent", "limit": 1})
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert len(first_body["items"]) == 1
    assert first_body["items"][0]["is_ai"] is True
    assert sum(first_body["counts_by_category"].values()) == 2
    assert first_body["next_cursor"]

    second = client.get(
        "/api/v1/log",
        params={"actor": "agent", "limit": 1, "cursor": first_body["next_cursor"]},
    )
    assert second.status_code == 200, second.text
    assert len(second.json()["items"]) == 1
    assert second.json()["items"][0]["id"] != first_body["items"][0]["id"]
    assert second.json()["next_cursor"] is None

    activity = client.get(
        "/api/v1/activity", params={"entity_type": "task", "entity_id": str(entity_id)}
    )
    assert activity.status_code == 200, activity.text
    assert activity.json()["items"][0]["is_ai"] is True
    assert activity.json()["items"][0]["auto_approved"] is True


def test_invalid_log_cursor_is_rejected(client: TestClient) -> None:
    response = client.get("/api/v1/log", params={"cursor": "garbage"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_CURSOR"
