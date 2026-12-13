"""IN-15 webhook: Google's push notification, its token check and its single job."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.clock import now
from scheduler.constants import GOOGLE_WATCH_TTL_SEC
from scheduler.models import OWNER_ID, Calendar, CalendarWatch, Job
from scheduler.seed.seeder import seed
from scheduler.services.calendar_watch import token_hash

CHANNEL = "channel-1"
TOKEN = "the-channel-token"


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    calendar = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="primary",
        summary="Tartib",
        color="#039be5",
        access_role="owner",
        read_meetings=True,
        writable=True,
    )
    db_session.add(calendar)
    db_session.flush()
    db_session.add(
        CalendarWatch(
            user_id=OWNER_ID,
            channel_id=CHANNEL,
            calendar_id=calendar.id,
            resource_id="resource-1",
            token_hash=token_hash(TOKEN),
            expires_at=now() + timedelta(seconds=GOOGLE_WATCH_TTL_SEC),
        )
    )
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def _post(client: TestClient, *, state: str, channel: str = CHANNEL, token: str = TOKEN):
    return client.post(
        "/api/v1/google/webhook",
        headers={
            "X-Goog-Channel-ID": channel,
            "X-Goog-Channel-Token": token,
            "X-Goog-Resource-State": state,
        },
    )


def _jobs(db_engine) -> list[Job]:
    with sessionmaker(db_engine)() as session:
        return list(session.scalars(select(Job)).all())


def test_an_unknown_channel_is_a_404_and_queues_nothing(client: TestClient, db_engine) -> None:
    response = _post(client, state="exists", channel="no-such-channel")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CHANNEL_NOT_FOUND"
    assert _jobs(db_engine) == []


def test_a_bad_token_is_a_404_and_queues_nothing(client: TestClient, db_engine) -> None:
    response = _post(client, state="exists", token="not-the-token")

    assert response.status_code == 404
    assert _jobs(db_engine) == []


def test_a_missing_token_is_a_404(client: TestClient) -> None:
    response = client.post(
        "/api/v1/google/webhook",
        headers={"X-Goog-Channel-ID": CHANNEL, "X-Goog-Resource-State": "exists"},
    )

    assert response.status_code == 404


def test_the_handshake_is_acknowledged_without_work(client: TestClient, db_engine) -> None:
    response = _post(client, state="sync")

    assert response.status_code == 200
    assert _jobs(db_engine) == []


def test_a_change_queues_exactly_one_calendar_sync(client: TestClient, db_engine) -> None:
    first = _post(client, state="exists")
    second = _post(client, state="exists")

    assert first.status_code == second.status_code == 200
    (job,) = _jobs(db_engine)
    assert job.kind == "sync_calendar"
    assert (job.dedupe_key or "").startswith("sync:")
    assert job.run_after > now()
    assert job.payload["calendar_id"]


def test_a_deletion_notification_also_syncs(client: TestClient, db_engine) -> None:
    response = _post(client, state="not_exists")

    assert response.status_code == 200
    (job,) = _jobs(db_engine)
    assert job.kind == "sync_calendar"
