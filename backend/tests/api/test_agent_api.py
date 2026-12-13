"""BE-21 agent tokens: scopes, auto-approval, held proposals, limits and revocation."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import AgentToken
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

CSRF = {"X-Requested-With": "tartib"}


@dataclass
class Clients:
    """One app acts as the owner (dependency override), one resolves tokens for real."""

    user: TestClient
    agent: TestClient


def _app(monkeypatch: pytest.MonkeyPatch, db_engine, *, as_user: bool) -> TestClient:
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
        _app(monkeypatch, db_engine, as_user=True) as user_client,
        _app(monkeypatch, db_engine, as_user=False) as agent_client,
    ):
        yield Clients(user=user_client, agent=agent_client)


def _token(
    clients: Clients,
    *,
    name: str = "planner",
    scopes: list[str] | None = None,
    auto_approve: list[str] | None = None,
    rate_limit: int | None = None,
) -> str:
    body = {
        "name": name,
        "scopes": scopes or ["tasks.create"],
        "auto_approve": auto_approve or [],
    }
    if rate_limit is not None:
        body["rate_limit_per_hour"] = rate_limit
    created = clients.user.post("/api/v1/agent/tokens", json=body, headers=CSRF)
    assert created.status_code == 201, created.text
    return created.json()["token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


TASK = {"title": "Write migration", "est_min": 30}


def test_a_created_token_is_returned_once_and_listed_without_it(clients: Clients) -> None:
    created = clients.user.post(
        "/api/v1/agent/tokens",
        json={"name": "planner", "scopes": ["read", "tasks.create"]},
        headers=CSRF,
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["token"].startswith("sch_")
    listed = clients.user.get("/api/v1/agent/tokens").json()["tokens"]
    (row,) = listed
    assert row["name"] == "planner"
    assert row["prefix"] == body["token"][len("sch_") : len("sch_") + 8]
    assert "token" not in row
    assert body["scopes"] == ["read", "tasks.create"]


def test_a_never_grantable_scope_is_rejected_by_name(clients: Clients) -> None:
    for scope in ("tasks.delete", "settings", "habits"):
        response = clients.user.post(
            "/api/v1/agent/tokens",
            json={"name": scope, "scopes": [scope]},
            headers=CSRF,
        )
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "INVALID_SCOPE"
        assert scope in response.json()["error"]["message"]


def test_auto_approve_cannot_exceed_the_token_scopes(clients: Clients) -> None:
    response = clients.user.post(
        "/api/v1/agent/tokens",
        json={"name": "planner", "scopes": ["tasks.create"], "auto_approve": ["plan.apply"]},
        headers=CSRF,
    )

    assert response.status_code == 422
    assert "plan.apply" in response.json()["error"]["message"]


def test_an_agent_without_auto_approve_gets_a_proposal_that_replays_on_approve(
    clients: Clients,
) -> None:
    token = _token(clients)

    held = clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token))

    assert held.status_code == 202, held.text
    assert held.json()["held"] is True
    proposal_id = held.json()["proposal_id"]
    # Nothing was created yet.
    assert clients.user.get("/api/v1/tasks").json()["items"] == []

    pending = clients.user.get("/api/v1/agent/proposals").json()["proposals"]
    (proposal,) = pending
    assert proposal["kind"] == "task_create"
    assert proposal["payload"]["title"] == "Write migration"

    approved = clients.user.post(f"/api/v1/agent/proposals/{proposal_id}/approve", headers=CSRF)

    assert approved.status_code == 200, approved.text
    assert approved.json()["proposal"]["status"] == "approved"
    (task,) = clients.user.get("/api/v1/tasks").json()["items"]
    assert task["created_by"] == "agent:planner"
    assert task["created_auto_approved"] is False
    assert task["is_ai"] is True
    assert task["is_auto"] is False


def test_an_auto_approved_scope_writes_immediately(clients: Clients) -> None:
    token = _token(clients, auto_approve=["tasks.create"])

    created = clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token))

    assert created.status_code == 201, created.text
    assert created.json()["created_by"] == "agent:planner"
    assert created.json()["created_auto_approved"] is True
    assert created.json()["is_auto"] is True


def test_an_agent_cannot_delete_a_task(clients: Clients) -> None:
    token = _token(clients, scopes=["tasks.create", "tasks.edit"], auto_approve=["tasks.create"])
    task = clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token)).json()

    deleted = clients.agent.delete(f"/api/v1/tasks/{task['id']}", headers=_bearer(token))

    assert deleted.status_code == 403
    assert deleted.json()["error"]["code"] == "FORBIDDEN_ACTOR"


def test_an_agent_cannot_read_the_proposal_queue(clients: Clients) -> None:
    token = _token(clients)

    response = clients.agent.get("/api/v1/agent/proposals", headers=_bearer(token))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_SCOPE"


def test_a_token_without_read_cannot_read(clients: Clients) -> None:
    token = _token(clients, scopes=["tasks.create"])

    response = clients.agent.get("/api/v1/tasks", headers=_bearer(token))

    assert response.status_code == 403


def test_a_revoked_token_is_a_401_and_past_actions_keep_their_actor(
    clients: Clients, db_session: Session
) -> None:
    token = _token(clients, auto_approve=["tasks.create"])
    created = clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token)).json()
    token_id = db_session.query(AgentToken).one().id

    revoked = clients.user.post(f"/api/v1/agent/tokens/{token_id}/revoke", headers=CSRF)
    after = clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token))

    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert after.status_code == 401
    assert after.json()["error"]["code"] == "AGENT_TOKEN_INVALID"
    # AGT-9: the task written before the revocation still names the agent.
    still_there = clients.user.get(f"/api/v1/tasks/{created['id']}").json()
    assert still_there["created_by"] == "agent:planner"


def test_the_hourly_limit_answers_429_with_retry_after(clients: Clients) -> None:
    token = _token(clients, scopes=["read"], rate_limit=1)

    first = clients.agent.get("/api/v1/version", headers=_bearer(token))
    second = clients.agent.get("/api/v1/version", headers=_bearer(token))

    assert first.status_code == 200, first.text
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "AGENT_RATE_LIMITED"
    assert int(second.headers["Retry-After"]) > 0


def test_the_activity_feed_marks_a_held_request(clients: Clients) -> None:
    token = _token(clients)
    clients.agent.post("/api/v1/tasks", json=TASK, headers=_bearer(token))

    feed = clients.user.get("/api/v1/agent/activity").json()["activity"]

    (row,) = [item for item in feed if item["path"] == "/api/v1/tasks"]
    assert row["held"] is True
    assert row["status"] == 202
