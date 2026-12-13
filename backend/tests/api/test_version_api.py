"""BE-27 live version, database bump triggers and replan coalescing (D-29)."""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import reset as reset_clock
from scheduler.clock import set_fixed
from scheduler.models import OWNER_ID, Heartbeat, Job, PlanRun
from scheduler.seed.seeder import seed
from scheduler.services import (
    calendar_sync,
    day_overrides,
    decisions,
    habits,
    placements,
    prayers,
    settings_admin,
    tasks,
    undo,
    vocab,
)
from scheduler.services.actor import ActorContext
from scheduler.services.jobs import enqueue_replan

EXEMPT_ROUTES: dict[str, str] = {
    "/api/v1/auth/logout": "auth only; no schedule data",
    "/api/v1/auth/magic-link": "auth only; no schedule data",
    "/api/v1/auth/me": "auth only; no schedule data",
    "/api/v1/auth/passkey/login/options": "auth only; no schedule data",
    "/api/v1/auth/passkey/login/verify": "auth only; no schedule data",
    "/api/v1/auth/passkey/register/options": "auth only; no schedule data",
    "/api/v1/auth/passkey/register/verify": "auth only; no schedule data",
    "/api/v1/auth/passkeys/{passkey_id}": "auth only; no schedule data",
    "/api/v1/auth/sessions/{session_id}": "auth only; no schedule data",
    "/api/v1/settings/secrets/{name}": "credentials only; no schedule data",
    "/api/v1/google/connect": "connection admin; the schedule is untouched until IN-03",
    "/api/v1/google/disconnect": "connection admin; stored events stay until deleted",
    "/api/v1/google/webhook": "queues a calendar sync (IN-15); the sync queues the replan itself",
    "/api/v1/onboarding/step": "first-run bookkeeping only; no schedule data",
    "/api/v1/capture/parse": "read-only parse; nothing is stored",
    "/api/v1/import-batches/{batch_id}/rows/{row}": "draft-row edit only; no schedule data",
    "/api/v1/import-batches/{batch_id}/commit": "each created task queues its own replan",
    "/api/v1/import-batches/{batch_id}/discard": "discarding a draft writes no schedule state",
    "/api/v1/agent/tokens": "token management only; no schedule data",
    "/api/v1/agent/tokens/{token_id}": "token management only; no schedule data",
    "/api/v1/agent/tokens/{token_id}/revoke": "token management only; no schedule data",
    "/api/v1/agent/proposals/{proposal_id}/approve": "replays the held action, which replans",
    "/api/v1/agent/proposals/{proposal_id}/reject": "refusing writes no schedule state",
    "/api/v1/calendars/{calendar_id}": "routing flags only; a calendar change replans on sync",
    "/api/v1/calendars/discover": "discovery upserts calendars; the sync job replans on changes",
    "/api/v1/settings/precedence/preview": "read-only what-if; nothing is written",
    "/api/v1/plan/run": "dry run; the planner itself does not replan",
    "/api/v1/plan/apply": "the replan consumer; applying must not queue another replan",
    "/api/v1/plan/reject": "rejecting a proposal writes no schedule state",
    # Mounted only by the test-mode router (BE-26): absent from every deployment, and the
    # fixture loader drives plan runs explicitly instead of asking for one.
    "/api/v1/__test/clock": "test-only route; the test-mode router never mounts in a deployment",
    "/api/v1/__test/seed/{scenario}": "test-only fixture loader; plans are run explicitly",
}

#: Mutating routes that must queue a replan, and the service module that owns the write.
REPLAN_SERVICES: tuple[tuple[str, ModuleType], ...] = (
    ("/api/v1/tasks", tasks),
    ("/api/v1/habits", habits),
    ("/api/v1/placements", placements),
    ("/api/v1/prayers", prayers),
    ("/api/v1/settings/import", settings_admin),
    ("/api/v1/settings/{section}", settings_admin),
    ("/api/v1/vocab", vocab),
    ("/api/v1/decisions", decisions),
    ("/api/v1/day-overrides", day_overrides),
    ("/api/v1/sync", calendar_sync),
    ("/api/v1/undo", undo),
)


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client
    reset_clock()


def _version(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/v1/version")
    assert response.status_code == 200, response.text
    return response.json()


def test_version_is_cheap_and_empty_before_any_plan(client: TestClient) -> None:
    payload = _version(client)
    assert payload["plan_run_id"] is None
    assert payload["ask_count"] == 0
    assert payload["safe_applied_last_min"] == 0
    assert payload["last_plan_at"] is None
    assert payload["worker_ok"] is False


def test_a_task_write_bumps_the_database_version(client: TestClient) -> None:
    before = _version(client)["data_version"]

    created = client.post("/api/v1/tasks", json={"title": "Bump the version"})
    assert created.status_code == 201, created.text
    after_create = _version(client)["data_version"]
    assert after_create > before

    task_id = created.json()["id"]
    edited = client.patch(f"/api/v1/tasks/{task_id}", json={"title": "Bump it again"})
    assert edited.status_code == 200, edited.text
    assert _version(client)["data_version"] > after_create


def test_worker_heartbeat_decides_worker_ok(client: TestClient, db_session: Session) -> None:
    instant = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    set_fixed(instant)
    db_session.add(Heartbeat(name="worker", beat_at=instant - timedelta(seconds=1)))
    db_session.commit()
    assert _version(client)["worker_ok"] is True

    db_session.query(Heartbeat).update(
        {"beat_at": instant - timedelta(hours=1)}, synchronize_session=False
    )
    db_session.commit()
    assert _version(client)["worker_ok"] is False


def test_proposed_run_reports_its_ask_count(client: TestClient, db_session: Session) -> None:
    run = PlanRun(
        user_id=OWNER_ID,
        trigger="manual",
        status="proposed",
        input_hash="seed",
        changes=[
            {"id": "c1", "classification": "ask"},
            {"id": "c2", "classification": "ask"},
            {"id": "c3", "classification": "safe"},
        ],
        requested_by="user",
    )
    db_session.add(run)
    db_session.commit()

    payload = _version(client)
    assert payload["plan_run_id"] == str(run.id)
    assert payload["ask_count"] == 2


def test_burst_of_edits_coalesces_into_one_replan(db_session: Session) -> None:
    base = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    for step in range(5):
        set_fixed(base + timedelta(milliseconds=400 * step))
        enqueue_replan(db_session, "task_change", debounce_sec=2)
    set_fixed(base + timedelta(seconds=10))
    db_session.commit()

    jobs = db_session.execute(select(Job).where(Job.kind == "replan")).scalars().all()
    assert len(jobs) == 1
    assert jobs[0].run_after == base + timedelta(milliseconds=1600, seconds=2)


def test_five_api_edits_queue_a_single_replan(client: TestClient, db_session: Session) -> None:
    created = client.post("/api/v1/tasks", json={"title": "Coalesce me"})
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    base = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    for step in range(5):
        set_fixed(base + timedelta(milliseconds=300 * step))
        edited = client.patch(f"/api/v1/tasks/{task_id}", json={"title": f"Edit {step}"})
        assert edited.status_code == 200, edited.text
    db_session.commit()

    jobs = db_session.execute(select(Job).where(Job.kind == "replan")).scalars().all()
    assert len(jobs) == 1


def test_every_mutating_route_either_replans_or_says_why_not() -> None:
    app = create_app()
    mutating = {
        (path, method.upper())
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    }
    classified: set[tuple[str, str]] = set()
    for path, module in REPLAN_SERVICES:
        assert "enqueue_replan" in inspect.getsource(module), (
            f"{module.__name__} no longer queues a replan for {path}"
        )
        classified |= {(route, method) for route, method in mutating if route.startswith(path)}

    exempt = {(route, method) for route, method in mutating if route in EXEMPT_ROUTES}
    unclassified = sorted(mutating - classified - exempt)
    assert not unclassified, (
        f"These mutating routes neither queue a replan nor declare why they do not: {unclassified}"
    )
    assert not (classified & exempt), "A route cannot be both replanning and exempt"


def test_version_counts_safe_changes_applied_in_the_last_minute(
    client: TestClient, db_session: Session
) -> None:
    instant = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
    set_fixed(instant)
    run = PlanRun(
        user_id=OWNER_ID,
        trigger="task_change",
        status="applied",
        input_hash="auto",
        changes=[
            {"id": "safe-1", "classification": "safe"},
            {"id": "safe-2", "classification": "safe"},
            {"id": "ask-1", "classification": "ask"},
        ],
        accepted_change_ids=["safe-1", "safe-2"],
        auto_applied=True,
        applied_at=instant - timedelta(seconds=5),
        requested_by="user",
    )
    db_session.add(run)
    db_session.commit()

    assert _version(client)["safe_applied_last_min"] == 2

    set_fixed(instant + timedelta(minutes=5))
    assert _version(client)["safe_applied_last_min"] == 0
