"""BE-19 settings versions, reset, export/import and precedence preview."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, AppSetting
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext
from scheduler.services.settings_models import PrecedenceSettings


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_settings_patch_is_versioned_audited_and_section_reset_only(
    client: TestClient, db_session: Session
) -> None:
    current = client.get("/api/v1/settings")
    assert current.status_code == 200, current.text
    body = current.json()
    assert body["meta"]["general"]["version"] == 1
    assert "properties" in body["json_schema"]["general"]
    assert body["google"]["client_id"] is None

    patched = client.patch(
        "/api/v1/settings/general",
        json={"version": 1, "data": {"timezone": "UTC"}},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["timezone"] == "UTC"
    assert patched.json()["version"] == 2

    conflict = client.patch(
        "/api/v1/settings/general",
        json={"version": 1, "data": {"display_name": "Stale write"}},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "SETTINGS_VERSION_CONFLICT"

    reset = client.post("/api/v1/settings/general/reset", json={"confirm": True})
    assert reset.status_code == 200, reset.text
    assert reset.json()["data"]["timezone"] == "Asia/Kolkata"
    assert db_session.get(AppSetting, (OWNER_ID, "general")) is not None
    assert db_session.get(AppSetting, (OWNER_ID, "block_rules")).version == 1

    audit = client.get("/api/v1/audit", params={"area": "settings"})
    assert audit.status_code == 200, audit.text
    assert [item["action"] for item in audit.json()["items"]][:2] == [
        "general.updated",
        "general.updated",
    ]


def test_export_import_round_trip_has_no_diff(client: TestClient) -> None:
    exported = client.get("/api/v1/settings/export")
    assert exported.status_code == 200, exported.text
    document = exported.json()
    assert document["version"] == 1
    assert "llm_api_key" not in str(document)
    imported = client.post("/api/v1/settings/import", json={"document": document, "dry_run": True})
    assert imported.status_code == 200, imported.text
    assert all(not section["changed"] for section in imported.json()["sections"].values())
    assert imported.json()["vocab"] == {
        "added": 0,
        "updated": 0,
        "unchanged": len(document["vocab"]),
    }

    document["settings"]["general"]["timezone"] = "UTC"
    applied = client.post("/api/v1/settings/import", json={"document": document, "dry_run": False})
    assert applied.status_code == 200, applied.text
    assert applied.json()["sections"]["general"]["changed"] is True
    after = client.get("/api/v1/settings")
    assert after.json()["general"]["timezone"] == "UTC"
    assert after.json()["meta"]["general"]["version"] == 2


def test_precedence_preview_warns_when_habits_rank_above_prayers(client: TestClient) -> None:
    order = list(PrecedenceSettings().order)
    order.remove("habits")
    order.insert(order.index("prayers"), "habits")
    response = client.post("/api/v1/settings/precedence/preview", json={"order": order})
    assert response.status_code == 200, response.text
    body = response.json()
    assert any("Moving Prayers below Habits" in item for item in body["warnings"])
    assert len(body["sample_changes"]) <= 10
    assert isinstance(body["changes_this_week"], dict)
