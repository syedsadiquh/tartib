"""BE-22 capture and bulk import: parse, review rows, commit per row, discard."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.services.capture.bulk as bulk_service
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, Calendar
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext
from scheduler.services.capture.llm_parse import LlmParseResult
from scheduler.services.tasks import TaskValidationError

PASTE = """\
cyber lab report | 2h | High | due tomorrow
Read a chapter
- Tidy the desk
"""


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    for name, google_id in (("Learnings", "learnings"), ("Arabic", "arabic")):
        db_session.add(
            Calendar(
                user_id=OWNER_ID,
                google_calendar_id=google_id,
                summary=name,
                color="#039be5",
                access_role="owner",
            )
        )
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def _batch(client: TestClient) -> dict:
    response = client.post("/api/v1/tasks/bulk", json={"mode": "parse", "text": PASTE})
    assert response.status_code == 201, response.text
    return response.json()


def test_one_line_parses_to_a_draft_without_storing(client: TestClient) -> None:
    response = client.post(
        "/api/v1/capture/parse",
        json={"text": "cyber lab report 2h high due 2027-01-05"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["llm_used"] is False
    draft = body["draft"]
    assert draft["est_min"] == 120
    assert draft["priority_key"] == "high"
    assert draft["subject_key"] == "cybersec"
    assert draft["calendar_inferred"] is True
    assert draft["deadline"] == "2027-01-05"
    # Nothing was created: the task list is empty.
    assert client.get("/api/v1/tasks").json()["items"] == []


def test_the_model_only_fills_what_the_parser_left_empty(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scheduler.models import AppSetting
    from scheduler.schemas.settings import SettingsPatchIn
    from scheduler.services import settings_admin

    version = db_session.scalar(
        select(AppSetting.version).where(
            AppSetting.user_id == OWNER_ID, AppSetting.section == "llm"
        )
    )
    settings_admin.patch(
        ActorContext("user"),
        db_session,
        "llm",
        SettingsPatchIn(data={"enabled": True}, version=int(version or 0)),
    )
    db_session.commit()
    monkeypatch.setattr(
        bulk_service.llm_parse,
        "parse_tasks",
        lambda *_args, **_kwargs: LlmParseResult(
            rows=[{"est_min": 150, "priority_key": "low"}], used=True
        ),
    )

    body = client.post(
        "/api/v1/capture/parse", json={"text": "tidy the desk", "use_llm": True}
    ).json()

    assert body["llm_used"] is True
    assert body["draft"]["est_min"] == 150
    assert body["draft"]["est_source"] == "llm"
    assert body["draft"]["priority_key"] == "low"
    assert "missing_estimate" not in body["draft"]["issues"]


def test_a_disabled_model_is_not_asked(client: TestClient) -> None:
    body = client.post("/api/v1/capture/parse", json={"text": "tidy", "use_llm": True}).json()

    assert body["llm_used"] is False
    assert body["llm_error"] is None


def test_a_paste_becomes_a_review_batch_with_stats(client: TestClient) -> None:
    body = _batch(client)

    assert body["status"] == "draft"
    assert [row["row"] for row in body["rows"]] == [1, 2, 3]
    assert body["rows"][0]["title"] == "cyber lab report"
    assert body["rows"][0]["calendar_inferred"] is True
    stats = body["stats"]
    assert stats["parsed"] == 3
    assert stats["complete"] == 1
    assert stats["missing_est"] == 2
    assert stats["no_calendar"] == 2
    assert stats["will_schedule"] == 1
    assert stats["will_flag"] == 2


def test_editing_a_row_refreshes_its_issues(client: TestClient) -> None:
    batch = _batch(client)

    edited = client.patch(
        f"/api/v1/import-batches/{batch['id']}/rows/2",
        json={"est_min": 30, "priority_key": "low"},
    )

    assert edited.status_code == 200, edited.text
    row = edited.json()["rows"][1]
    assert row["est_min"] == 30
    assert row["priority_key"] == "low"
    assert "missing_estimate" not in row["issues"]
    assert edited.json()["stats"]["missing_est"] == 1


def test_an_edit_with_an_unknown_priority_is_rejected(client: TestClient) -> None:
    batch = _batch(client)

    response = client.patch(
        f"/api/v1/import-batches/{batch['id']}/rows/2", json={"priority_key": "ultra"}
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_VOCAB"


def test_commit_creates_tasks_and_reports_each_row(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    batch = _batch(client)
    real_create = bulk_service.tasks_service.create

    def flaky(actor, session, payload):
        if payload.title == "Read a chapter":
            raise TaskValidationError("BOOM", "nope", {})
        return real_create(actor, session, payload)

    monkeypatch.setattr(bulk_service.tasks_service, "create", flaky)

    body = client.post(f"/api/v1/import-batches/{batch['id']}/commit", json={}).json()

    assert body["status"] == "committed"
    results = {item["row"]: item for item in body["results"]}
    assert results[1]["status"] == "created"
    assert results[2]["status"] == "rejected"
    assert results[2]["reason"] == "BOOM"
    assert results[3]["status"] == "created"
    titles = [task["title"] for task in client.get("/api/v1/tasks").json()["items"]]
    assert "cyber lab report" in titles
    assert "Read a chapter" not in titles


def test_commit_can_run_the_planner(client: TestClient) -> None:
    batch = _batch(client)

    body = client.post(
        f"/api/v1/import-batches/{batch['id']}/commit", json={"rows": [1], "then_plan": True}
    ).json()

    assert body["plan_run_id"] is not None
    assert [item["row"] for item in body["results"]] == [1]


def test_committing_a_discarded_batch_is_a_409(client: TestClient) -> None:
    batch = _batch(client)
    client.post(f"/api/v1/import-batches/{batch['id']}/discard")

    response = client.post(f"/api/v1/import-batches/{batch['id']}/commit", json={})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BATCH_CLOSED"


def test_an_unknown_batch_is_a_404(client: TestClient) -> None:
    response = client.get("/api/v1/import-batches/11111111-1111-1111-1111-111111111111")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "BATCH_NOT_FOUND"
