"""BE-06 request replay behavior and the public undo route's API reference."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import Body, Depends
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_session
from scheduler.constants import API_PREFIX
from scheduler.models import OWNER_ID, Activity


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    calls = {"count": 0}

    @app.post(f"{API_PREFIX}/test/mutation")
    def mutation(
        body: Annotated[dict[str, object], Body()],
        session: Annotated[Session, Depends(get_session)],
    ) -> dict[str, object]:
        calls["count"] += 1
        session.add(
            Activity(
                user_id=OWNER_ID,
                entity_type="test",
                kind="mutate",
                summary="mutation committed with replay key",
                actor="user",
            )
        )
        return {"call": calls["count"], "body": body}

    @app.post(f"{API_PREFIX}/test/other")
    def other() -> dict[str, bool]:
        return {"called": True}

    app.state.mutation_calls = calls
    app.state.db_engine = db_engine
    with TestClient(app) as test_client:
        yield test_client


def test_idempotent_replay_returns_the_same_json_without_repeating_mutation(
    client: TestClient,
) -> None:
    headers = {"Idempotency-Key": "test-key-1"}
    first = client.post(f"{API_PREFIX}/test/mutation", json={"value": 9}, headers=headers)
    second = client.post(f"{API_PREFIX}/test/mutation", json={"value": 9}, headers=headers)

    assert first.status_code == second.status_code == 200
    assert second.json() == first.json()
    assert client.app.state.mutation_calls["count"] == 1
    with sessionmaker(client.app.state.db_engine)() as session:
        assert session.scalar(select(func.count()).select_from(Activity)) == 1


def test_idempotency_key_cannot_be_reused_for_another_path(client: TestClient) -> None:
    headers = {"Idempotency-Key": "test-key-2"}
    client.post(f"{API_PREFIX}/test/mutation", json={}, headers=headers)

    response = client.post(f"{API_PREFIX}/test/other", headers=headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_undo_route_is_described_in_swagger_and_openapi(client: TestClient) -> None:
    path = f"{API_PREFIX}/undo/{{token}}"
    operation = client.get("/api/openapi.json").json()["paths"][path]["post"]

    assert client.get("/api/docs").status_code == 200
    assert operation["summary"] == "Undo a recent mutation"
    assert "same actor" in operation["description"]
    assert "410" in operation["responses"]
    assert "ErrorEnvelope" in str(operation["responses"]["410"])
    assert any(
        parameter["name"] == "Idempotency-Key" and parameter["in"] == "header"
        for parameter in operation["parameters"]
    )


def test_undo_requires_authentication(client: TestClient) -> None:
    response = client.post(f"{API_PREFIX}/undo/unknown")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"
