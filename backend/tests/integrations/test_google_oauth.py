"""IN-02 Google OAuth mechanics: code exchange, refresh and dead grants."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from google.auth.exceptions import RefreshError
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.integrations.crypto as crypto
import scheduler.integrations.google.oauth as oauth
import scheduler.services.secrets as secrets_service
from scheduler.clock import now
from scheduler.models import OWNER_ID, GoogleAccount
from scheduler.seed.seeder import seed


def _env() -> SimpleNamespace:
    return SimpleNamespace(
        APP_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"),
        GOOGLE_CLIENT_ID="client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="client-secret",
        NOTION_TOKEN="",
        LLM_API_KEY="",
        VAPID_PRIVATE_KEY="",
        DISCORD_ALERT_WEBHOOK_URL="",
        HEALTHCHECK_PING_URL="",
        SMTP_PASSWORD="",
    )


@pytest.fixture(autouse=True)
def _seeded(db_session: Session) -> None:
    """Every ``app_setting`` section exists; the latency of seeding is trivial."""
    seed(db_session)
    db_session.commit()


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    namespace = _env()
    for module in (crypto, secrets_service):
        monkeypatch.setattr(module, "get_env", lambda: namespace)
    return namespace


def _account(session: Session, *, expires_in_min: int, status: str = "connected") -> GoogleAccount:
    row = GoogleAccount(
        id=1,
        user_id=OWNER_ID,
        email="owner@example.com",
        scopes=list(oauth.SCOPES),
        refresh_token_enc=crypto.encrypt(b"refresh-token-1"),
        access_token_enc=crypto.encrypt(b"stale-access-token"),
        access_expires_at=now() + timedelta(minutes=expires_in_min),
        status=status,
    )
    session.add(row)
    session.commit()
    return row


def test_exchange_code_returns_tokens_scopes_and_the_account_email(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_fetch(flow, code: str) -> None:
        assert code == "the-code"
        flow.oauth2session.token = {
            "access_token": "access-token-1",
            "refresh_token": "refresh-token-1",
            "expires_at": (now() + timedelta(hours=1)).timestamp(),
            "scope": [*oauth.SCOPES],
            "id_token": "raw-id-token",
        }

    monkeypatch.setattr(oauth, "_fetch_token", fake_fetch)
    monkeypatch.setattr(
        oauth, "_verify_id_token", lambda raw, client_id: {"email": "owner@example.com"}
    )

    tokens = oauth.exchange_code(
        "the-code",
        client_id="client-id.apps.googleusercontent.com",
        client_secret="client-secret",
        redirect_uri="http://localhost:3000/api/v1/google/callback",
        state="state-1",
        code_verifier="verifier-1",
    )

    assert tokens.access_token == "access-token-1"
    assert tokens.refresh_token == "refresh-token-1"
    assert tokens.email == "owner@example.com"
    assert tokens.expires_at > now()
    assert set(tokens.scopes) == set(oauth.SCOPES)


def test_exchange_code_without_a_refresh_token_is_reported(
    env: SimpleNamespace, monkeypatch
) -> None:
    def fake_fetch(flow, code: str) -> None:
        flow.oauth2session.token = {
            "access_token": "access-token-1",
            "expires_at": (now() + timedelta(hours=1)).timestamp(),
            "id_token": "raw-id-token",
        }

    monkeypatch.setattr(oauth, "_fetch_token", fake_fetch)
    monkeypatch.setattr(
        oauth, "_verify_id_token", lambda raw, client_id: {"email": "owner@example.com"}
    )

    tokens = oauth.exchange_code(
        "the-code",
        client_id="client-id.apps.googleusercontent.com",
        client_secret="client-secret",
        redirect_uri="http://localhost:3000/api/v1/google/callback",
        state="state-1",
        code_verifier="verifier-1",
    )

    assert tokens.refresh_token is None


def test_get_credentials_refreshes_and_reseals_a_stale_access_token(
    db_session: Session, env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    _account(db_session, expires_in_min=-30)
    refreshed: list[str] = []

    def fake_refresh(credentials) -> None:
        refreshed.append(credentials.refresh_token)
        credentials.token = "fresh-access-token"
        credentials.expiry = now() + timedelta(hours=1)

    monkeypatch.setattr(oauth, "_refresh_credentials", fake_refresh)

    credentials = oauth.get_credentials(db_session)

    assert refreshed == ["refresh-token-1"]
    assert credentials.token == "fresh-access-token"
    row = db_session.scalar(select(GoogleAccount).where(GoogleAccount.user_id == OWNER_ID))
    assert row is not None
    assert row.status == "connected"
    assert row.access_token_enc is not None
    assert crypto.decrypt(row.access_token_enc) == b"fresh-access-token"
    assert row.last_ok_at is not None


def test_get_credentials_marks_a_dead_grant_revoked(
    db_session: Session, env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    _account(db_session, expires_in_min=-30)

    def fake_refresh(credentials) -> None:
        raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(oauth, "_refresh_credentials", fake_refresh)

    with pytest.raises(oauth.GoogleAuthError) as raised:
        oauth.get_credentials(db_session)

    assert raised.value.status == 409
    row = db_session.scalar(select(GoogleAccount).where(GoogleAccount.user_id == OWNER_ID))
    assert row is not None
    assert row.status == "revoked"
    assert row.last_error is not None and "invalid_grant" in row.last_error


def test_get_credentials_reuses_a_valid_access_token_without_refreshing(
    db_session: Session, env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    _account(db_session, expires_in_min=45)

    def explode(credentials) -> None:
        raise AssertionError("a valid access token must not be refreshed")

    monkeypatch.setattr(oauth, "_refresh_credentials", explode)

    credentials = oauth.get_credentials(db_session)

    assert credentials.token == "stale-access-token"


def test_refresh_access_token_parses_google_response(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        oauth,
        "_post_form",
        lambda url, data: {"access_token": "fresh", "expires_in": 3599, "scope": "openid email"},
    )

    tokens = oauth.refresh_access_token("refresh-token-1", "client-id", "client-secret")

    assert tokens.access_token == "fresh"
    assert tokens.expires_at > now()
    assert tokens.scopes == ("openid", "email")


def test_missing_client_credentials_are_reported(db_session: Session, monkeypatch) -> None:
    empty = SimpleNamespace(
        APP_ENCRYPTION_KEY=Fernet.generate_key().decode("ascii"),
        GOOGLE_CLIENT_ID="",
        GOOGLE_CLIENT_SECRET="",
        NOTION_TOKEN="",
        LLM_API_KEY="",
        VAPID_PRIVATE_KEY="",
        DISCORD_ALERT_WEBHOOK_URL="",
        HEALTHCHECK_PING_URL="",
        SMTP_PASSWORD="",
    )
    monkeypatch.setattr(secrets_service, "get_env", lambda: empty)

    with pytest.raises(oauth.GoogleAuthError) as raised:
        oauth.client_credentials(db_session)

    assert raised.value.status == 503
    assert "google_client_id" in raised.value.reason
