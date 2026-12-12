"""BE-26 test-only scenario seeding and clock control.

The router exists only when ``APP_ENV == "test"``; these tests prove both halves:
that a test-mode process can wipe and load each named scenario, and that a
production (or development) process does not serve the routes at all.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Literal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.app as app_module
import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now as clock_now
from scheduler.clock import reset as reset_clock
from scheduler.config import Env
from scheduler.models import PrayerInstance
from scheduler.services.actor import ActorContext

SCENARIOS = ("empty", "typical_week", "overload_thu", "qada_day", "agent_import")


def _env(name: Literal["dev", "test", "prod"]) -> Env:
    if name == "prod":
        return Env(
            APP_ENV=name,
            APP_ENCRYPTION_KEY="test-encryption-key",
            APP_SESSION_SECRET="test-session-secret",
            OWNER_EMAIL="owner@example.test",
        )
    return Env(APP_ENV=name)


@pytest.fixture()
def test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend the process boots with ``APP_ENV=test`` so the router mounts."""
    monkeypatch.setattr(app_module, "get_env", lambda: _env("test"))


@pytest.fixture()
def client(
    db_engine, db_session: Session, test_mode: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    del db_session
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client
    reset_clock()


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_every_named_scenario_loads(client: TestClient, scenario: str) -> None:
    response = client.post(f"/api/v1/__test/seed/{scenario}")
    assert response.status_code == 200, response.text
    assert response.json() == {"scenario": scenario, "seeded": True}

    tasks = client.get("/api/v1/tasks")
    assert tasks.status_code == 200, tasks.text
    habits = client.get("/api/v1/habits")
    assert habits.status_code == 200, habits.text
    if scenario == "empty":
        assert tasks.json()["items"] == []


def test_seeding_twice_wipes_instead_of_duplicating(client: TestClient) -> None:
    first = client.post("/api/v1/__test/seed/typical_week")
    assert first.status_code == 200, first.text
    count = len(client.get("/api/v1/tasks").json()["items"])

    second = client.post("/api/v1/__test/seed/typical_week")
    assert second.status_code == 200, second.text
    assert len(client.get("/api/v1/tasks").json()["items"]) == count


def test_unknown_scenario_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/__test/seed/no_such_scenario")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "UNKNOWN_TEST_SCENARIO"


def test_qada_day_scenario_carries_a_pending_qada(client: TestClient, db_engine) -> None:
    assert client.post("/api/v1/__test/seed/qada_day").status_code == 200
    with sessionmaker(db_engine)() as session:
        pending = session.execute(
            select(PrayerInstance).where(PrayerInstance.state == "qada")
        ).scalars()
        assert [prayer.name for prayer in pending] == ["dhuhr"]


def test_clock_freezes_the_process_instant(client: TestClient) -> None:
    instant = "2026-12-13T09:00:00+05:30"
    response = client.post("/api/v1/__test/clock", json={"now": instant})
    assert response.status_code == 200, response.text
    assert clock_now() == datetime(2026, 12, 13, 3, 30, tzinfo=UTC)
    assert clock_now().tzinfo is not None


def test_clock_rejects_a_naive_instant(client: TestClient) -> None:
    response = client.post("/api/v1/__test/clock", json={"now": "2026-12-13T09:00:00"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("app_env", ["prod", "dev"])
def test_routes_are_absent_outside_test_mode(app_env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_module, "get_env", lambda: _env(app_env))
    app = create_app()

    paths = app.openapi()["paths"]
    assert not any(path.startswith("/api/v1/__test") for path in paths)

    with TestClient(app) as test_client:
        seeded = test_client.post("/api/v1/__test/seed/empty")
        assert seeded.status_code == 404
        frozen = test_client.post("/api/v1/__test/clock", json={"now": "2026-12-13T09:00:00+05:30"})
        assert frozen.status_code == 404
    reset_clock()
