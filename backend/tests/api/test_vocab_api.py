"""BE-20 vocabulary CRUD, reference protection, buffers and audit behavior."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, AppSetting, AuditEntry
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


def test_effort_add_creates_buffer_and_audits(client: TestClient, db_engine) -> None:
    added = client.post("/api/v1/vocab/effort", json={"key": "deep", "label": "Deep work"})
    assert added.status_code == 201, added.text
    effort = added.json()
    with sessionmaker(db_engine)() as session:
        rules = session.get(AppSetting, (OWNER_ID, "block_rules"))
        assert rules is not None
        assert rules.data["buffers_by_effort"]["deep"] == 0
        assert rules.version == 2
        assert session.query(AuditEntry).filter_by(area="vocab:effort").count() == 1
        assert session.query(AuditEntry).filter_by(area="settings").count() == 1

    task = client.post("/api/v1/tasks", json={"title": "Focus", "effort_key": "deep"})
    assert task.status_code == 201, task.text
    blocked = client.delete(f"/api/v1/vocab/effort/{effort['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "VOCAB_IN_USE"
    assert blocked.json()["error"]["details"]["counts"]["tasks"] == 1

    disabled = client.delete(f"/api/v1/vocab/effort/{effort['id']}", params={"disable": "true"})
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["deleted"] is False
    assert disabled.json()["enabled"] is False
    listing = client.get("/api/v1/vocab/effort")
    assert listing.status_code == 200
    assert any(
        item["id"] == effort["id"] and not item["enabled"] for item in listing.json()["items"]
    )


def test_vocabulary_rename_keeps_key_and_split_mode_requires_behaviour(client: TestClient) -> None:
    created = client.post("/api/v1/vocab/subject", json={"key": "science", "label": "Science"})
    assert created.status_code == 201, created.text
    renamed = client.patch(
        f"/api/v1/vocab/subject/{created.json()['id']}", json={"label": "Natural science"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["key"] == "science"
    assert renamed.json()["label"] == "Natural science"

    invalid = client.post("/api/v1/vocab/split_mode", json={"key": "special", "label": "Special"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_SPLIT_BEHAVIOUR"
    valid = client.post(
        "/api/v1/vocab/split_mode",
        json={"key": "special", "label": "Special", "meta": {"behaviour": "auto"}},
    )
    assert valid.status_code == 201, valid.text


def test_reorder_requires_exact_ids_and_updates_order(client: TestClient) -> None:
    current = client.get("/api/v1/vocab/priority").json()["items"]
    reversed_ids = [item["id"] for item in reversed(current)]
    bad = client.post("/api/v1/vocab/priority/reorder", json={"ids": reversed_ids[:-1]})
    assert bad.status_code == 400
    good = client.post("/api/v1/vocab/priority/reorder", json={"ids": reversed_ids})
    assert good.status_code == 200, good.text
    assert [item["id"] for item in good.json()["items"]] == reversed_ids
    assert [item["sort"] for item in good.json()["items"]] == list(range(1, len(current) + 1))
