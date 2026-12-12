"""IN-02 Google account connect, status and disconnect endpoints (SET-1)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.integrations.crypto as crypto
import scheduler.integrations.google.oauth as oauth
import scheduler.services.google as google_service
import scheduler.services.secrets as secrets_service
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.models import OWNER_ID, AuditEntry, GoogleAccount, Job, OAuthState
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext


def _env() -> SimpleNamespace:
    return SimpleNamespace(
        APP_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"),
        APP_BASE_URL="http://localhost:3000",
        GOOGLE_CLIENT_ID="client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="client-secret",
        NOTION_TOKEN="",
        LLM_API_KEY="",
        VAPID_PRIVATE_KEY="",
        DISCORD_ALERT_WEBHOOK_URL="",
        HEALTHCHECK_PING_URL="",
        SMTP_PASSWORD="",
    )


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    env = _env()
    seed(db_session)
    db_session.commit()
    for module in (crypto, secrets_service, google_service):
        monkeypatch.setattr(module, "get_env", lambda: env)
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def _stub_google(monkeypatch: pytest.MonkeyPatch, *, email: str = "owner@example.com") -> None:
    """Answer the token exchange and the id_token check without touching Google."""

    def fake_fetch(flow, code: str) -> None:
        assert code == "the-code"
        flow.oauth2session.token = {
            "access_token": "access-token-1",
            "refresh_token": "refresh-token-1",
            "expires_at": (now() + timedelta(hours=1)).timestamp(),
            "scope": ["https://www.googleapis.com/auth/calendar", "openid", "email"],
            "id_token": "raw-id-token",
        }

    monkeypatch.setattr(oauth, "_fetch_token", fake_fetch)
    monkeypatch.setattr(oauth, "_verify_id_token", lambda raw, client_id: {"email": email})


def _start(client: TestClient) -> str:
    connect = client.post("/api/v1/google/connect")
    assert connect.status_code == 200
    return connect.json()["auth_url"]


def test_connect_returns_a_consent_url_and_stores_a_single_use_state(
    client: TestClient, db_engine
) -> None:
    url = _start(client)

    assert url.startswith(oauth.AUTHORIZATION_ENDPOINT)
    assert "code_challenge=" in url
    assert "access_type=offline" in url
    assert "prompt=consent" in url
    with sessionmaker(db_engine)() as session:
        rows = session.scalars(select(OAuthState)).all()
        assert len(rows) == 1
        assert rows[0].state in url
        assert rows[0].code_verifier not in url


def test_callback_stores_encrypted_tokens_and_redirects_to_the_settings_screen(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_google(monkeypatch)
    url = _start(client)
    state = url.split("state=")[1].split("&")[0]

    response = client.get(
        "/api/v1/google/callback",
        params={"state": state, "code": "the-code"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == "http://localhost:3000/settings/google?connected=1"
    assert "access-token-1" not in response.text
    with sessionmaker(db_engine)() as session:
        account = session.scalar(select(GoogleAccount).where(GoogleAccount.user_id == OWNER_ID))
        assert account is not None
        assert account.email == "owner@example.com"
        assert account.status == "connected"
        assert account.last_ok_at is not None
        assert crypto.decrypt(account.refresh_token_enc) == b"refresh-token-1"
        assert account.access_token_enc is not None
        assert crypto.decrypt(account.access_token_enc) == b"access-token-1"
        assert session.get(OAuthState, state) is None
        audit = session.scalar(select(AuditEntry).where(AuditEntry.area == "google"))
        assert audit is not None
        assert audit.action == "connect"
        assert "refresh-token-1" not in str(audit.after)


def test_callback_refuses_an_unknown_or_replayed_state(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_google(monkeypatch)

    response = client.get(
        "/api/v1/google/callback",
        params={"state": "not-a-state", "code": "the-code"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"].endswith("error=oauth_state_invalid")


def test_callback_reports_a_failed_consent_without_storing_anything(
    client: TestClient, db_engine
) -> None:
    url = _start(client)
    state = url.split("state=")[1].split("&")[0]

    response = client.get(
        "/api/v1/google/callback",
        params={"state": state, "error": "access_denied"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"].endswith("error=access_denied")
    with sessionmaker(db_engine)() as session:
        assert session.scalar(select(GoogleAccount)) is None


def test_status_reports_health_without_returning_tokens(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = client.get("/api/v1/google/status").json()
    assert empty["connected"] is False
    assert empty["redirect_uri"] == "http://localhost:3000/api/v1/google/callback"

    _stub_google(monkeypatch)
    url = _start(client)
    state = url.split("state=")[1].split("&")[0]
    client.get(
        "/api/v1/google/callback",
        params={"state": state, "code": "the-code"},
        follow_redirects=False,
    )

    response = client.get("/api/v1/google/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["connected"] is True
    assert payload["email"] == "owner@example.com"
    assert payload["status"] == "connected"
    assert payload["scopes"] == [
        "https://www.googleapis.com/auth/calendar",
        "openid",
        "email",
    ]
    assert "access-token-1" not in response.text
    assert "refresh-token-1" not in response.text


def test_disconnect_needs_confirmation_then_revokes_and_deletes(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_google(monkeypatch)
    url = _start(client)
    state = url.split("state=")[1].split("&")[0]
    client.get(
        "/api/v1/google/callback",
        params={"state": state, "code": "the-code"},
        follow_redirects=False,
    )
    revoked: list[str] = []
    monkeypatch.setattr(oauth, "revoke", lambda token: revoked.append(token))

    blocked = client.post("/api/v1/google/disconnect", json={"confirm": False})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "CONFIRM_REQUIRED"

    done = client.post("/api/v1/google/disconnect", json={"confirm": True})

    assert done.status_code == 204
    assert revoked == ["refresh-token-1"]
    with sessionmaker(db_engine)() as session:
        assert session.scalar(select(GoogleAccount)) is None
        actions = [
            entry.action
            for entry in session.scalars(select(AuditEntry).where(AuditEntry.area == "google"))
        ]
        assert actions == ["connect", "disconnect"]


def test_google_endpoints_are_user_only(client: TestClient) -> None:
    client.app.dependency_overrides[get_actor] = lambda: ActorContext("agent:assistant")

    for method, path in (
        ("post", "/api/v1/google/connect"),
        ("get", "/api/v1/google/status"),
        ("post", "/api/v1/google/disconnect"),
    ):
        response = (
            client.post(path, json={"confirm": True}) if method == "post" else client.get(path)
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN_SCOPE"


def test_callback_queues_calendar_discovery(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """IN-03: connecting is what triggers the first discovery pass."""
    _stub_google(monkeypatch)
    url = _start(client)
    state = url.split("state=")[1].split("&")[0]

    client.get(
        "/api/v1/google/callback",
        params={"state": state, "code": "the-code"},
        follow_redirects=False,
    )

    with sessionmaker(db_engine)() as session:
        kinds = [job.kind for job in session.scalars(select(Job)).all()]
        assert "discover_calendars" in kinds
