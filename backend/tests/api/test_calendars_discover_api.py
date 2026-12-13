"""IN-03: ``POST /calendars/discover`` and who may read the calendar list."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

CSRF = {"X-Requested-With": "tartib"}


@dataclass
class Clients:
    user: TestClient
    agent: TestClient


def _app(*, as_user: bool) -> TestClient:
    app = create_app()
    if as_user:
        app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    return TestClient(app)


@pytest.fixture()
def clients(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[Clients]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    with (
        _app(as_user=True) as user_client,
        _app(as_user=False) as agent_client,
    ):
        yield Clients(user=user_client, agent=agent_client)


def _token(clients: Clients, scopes: list[str]) -> str:
    created = clients.user.post(
        "/api/v1/agent/tokens",
        json={"name": f"reader-{'-'.join(scopes)}", "scopes": scopes},
        headers=CSRF,
    )
    assert created.status_code == 201, created.text
    return created.json()["token"]


def test_discovery_runs_in_the_request_and_is_idempotent(clients: Clients) -> None:
    first = clients.user.post("/api/v1/calendars/discover", headers=CSRF)

    assert first.status_code == 200, first.text
    body = first.json()
    assert body["calendars"] >= 1
    assert body["created"] == body["calendars"]

    second = clients.user.post("/api/v1/calendars/discover", headers=CSRF)

    assert second.status_code == 200
    assert second.json()["created"] == 0
    assert second.json()["updated"] == 0

    listed = clients.user.get("/api/v1/calendars")
    assert listed.status_code == 200
    assert len(listed.json()) == body["calendars"]
    # SET-2: discovery never guesses which calendar is safe to write.
    assert all(row["writable"] is False for row in listed.json())


def test_calendars_stay_owner_only_even_with_read(clients: Clients) -> None:
    """IN-03's router makes calendars owner-only; the catalogue's `A:read` note is stale."""
    token = _token(clients, ["read"])
    bearer = {"Authorization": f"Bearer {token}"}

    listed = clients.agent.get("/api/v1/calendars", headers=bearer)
    discovered = clients.agent.post("/api/v1/calendars/discover", headers=bearer)

    assert listed.status_code == 403
    assert discovered.status_code == 403
    assert discovered.json()["error"]["code"] == "FORBIDDEN_SCOPE"
