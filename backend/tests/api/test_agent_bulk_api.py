"""BE-22 slice 3: the agent's one-shot bulk commit, its limit and its held proposal."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, Calendar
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
    db_session.add(
        Calendar(
            user_id=OWNER_ID,
            google_calendar_id="tasks",
            summary="Tasks & Todos",
            color="#4285F4",
            access_role="owner",
            writable=True,
        )
    )
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    with (
        _app(as_user=True) as user_client,
        _app(as_user=False) as agent_client,
    ):
        yield Clients(user=user_client, agent=agent_client)


def _token(
    clients: Clients, *, auto_approve: list[str] | None = None, batch_max: int | None = None
) -> str:
    body: dict = {"name": "planner", "scopes": ["tasks.create"], "auto_approve": auto_approve or []}
    if batch_max is not None:
        body["batch_max"] = batch_max
    created = clients.user.post("/api/v1/agent/tokens", json=body, headers=CSRF)
    assert created.status_code == 201, created.text
    return created.json()["token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _row(number: int, title: str, **extra) -> dict:
    return {"row": number, "title": title, "est_min": 30, **extra}


def _commit(rows: list[dict]) -> dict:
    return {"mode": "commit", "rows": rows}


def test_the_owner_can_commit_rows_in_one_call(clients: Clients) -> None:
    response = clients.user.post(
        "/api/v1/tasks/bulk",
        json=_commit([_row(1, "Write migration"), _row(2, "Run migration")]),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "created"
    assert [item["status"] for item in body["results"]] == ["created", "created"]
    titles = [task["title"] for task in clients.user.get("/api/v1/tasks").json()["items"]]
    assert titles == ["Run migration", "Write migration"] or set(titles) == {
        "Write migration",
        "Run migration",
    }


def test_an_auto_approved_token_writes_immediately(clients: Clients) -> None:
    token = _token(clients, auto_approve=["tasks.create"])

    response = clients.agent.post(
        "/api/v1/tasks/bulk", json=_commit([_row(1, "Bulk task")]), headers=_bearer(token)
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "created"
    task = clients.user.get("/api/v1/tasks").json()["items"][0]
    assert task["created_by"] == "agent:planner"
    assert task["created_auto_approved"] is True
    assert task["is_ai"] is True


def test_a_token_without_auto_approve_gets_a_proposal_and_a_review_batch(
    clients: Clients,
) -> None:
    token = _token(clients)

    held = clients.agent.post(
        "/api/v1/tasks/bulk",
        json=_commit([_row(1, "Agent row one"), _row(2, "Agent row two")]),
        headers=_bearer(token),
    )

    assert held.status_code == 202, held.text
    body = held.json()
    assert body["status"] == "held"
    assert body["batch_id"]
    # CAP-4 parity: the rows are in the same review table a paste produces.
    batch = clients.user.get(f"/api/v1/import-batches/{body['batch_id']}").json()
    assert batch["source"] == "agent"
    assert batch["status"] == "draft"
    assert [row["title"] for row in batch["rows"]] == ["Agent row one", "Agent row two"]
    # Nothing was created yet.
    assert clients.user.get("/api/v1/tasks").json()["items"] == []

    approved = clients.user.post(
        f"/api/v1/agent/proposals/{body['proposal_id']}/approve", headers=CSRF
    )

    assert approved.status_code == 200, approved.text
    assert approved.json()["result"]["created"] == 2
    titles = {task["title"] for task in clients.user.get("/api/v1/tasks").json()["items"]}
    assert titles == {"Agent row one", "Agent row two"}
    assert clients.user.get(f"/api/v1/import-batches/{body['batch_id']}").json()["status"] == (
        "committed"
    )


def test_the_batch_max_is_enforced_before_anything_is_stored(clients: Clients) -> None:
    token = _token(clients, auto_approve=["tasks.create"], batch_max=1)

    response = clients.agent.post(
        "/api/v1/tasks/bulk",
        json=_commit([_row(1, "One"), _row(2, "Two")]),
        headers=_bearer(token),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "BATCH_TOO_LARGE"
    assert response.json()["error"]["details"]["batch_max"] == 1
    assert clients.user.get("/api/v1/tasks").json()["items"] == []


def test_duplicate_row_numbers_are_rejected(clients: Clients) -> None:
    response = clients.user.post(
        "/api/v1/tasks/bulk", json=_commit([_row(1, "One"), _row(1, "Again")])
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DUPLICATE_ROW"


def test_dependencies_link_within_the_batch(clients: Clients) -> None:
    rows = [
        _row(1, "Write migration"),
        {**_row(2, "Run migration"), "depends_on_rows": [1]},
    ]

    body = clients.user.post("/api/v1/tasks/bulk", json=_commit(rows)).json()

    second = body["results"][1]["task_id"]
    detail = clients.user.get(f"/api/v1/tasks/{second}").json()
    first = body["results"][0]["task_id"]
    assert [item["id"] for item in detail["depends_on"]] == [first]
