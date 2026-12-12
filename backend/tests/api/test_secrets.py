"""IN-01 redacted settings secrets API and OpenAPI documentation."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.integrations.crypto as crypto
import scheduler.services.secrets as secrets_service
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.models import OWNER_ID, AuditEntry, Secret
from scheduler.services.actor import ActorContext


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    key = Fernet.generate_key().decode("ascii")
    env = SimpleNamespace(
        APP_ENCRYPTION_KEY=key,
        GOOGLE_CLIENT_ID="",
        GOOGLE_CLIENT_SECRET="",
        NOTION_TOKEN="",
        LLM_API_KEY="",
        VAPID_PRIVATE_KEY="",
        DISCORD_ALERT_WEBHOOK_URL="",
        HEALTHCHECK_PING_URL="",
        SMTP_PASSWORD="",
    )
    monkeypatch.setattr(crypto, "get_env", lambda: env)
    monkeypatch.setattr(secrets_service, "get_env", lambda: env)
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_get_secret_list_never_returns_database_or_environment_values(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        secrets_service,
        "get_env",
        lambda: SimpleNamespace(
            GOOGLE_CLIENT_ID="",
            GOOGLE_CLIENT_SECRET="",
            NOTION_TOKEN="environment-notion-token",
            LLM_API_KEY="",
            VAPID_PRIVATE_KEY="",
            DISCORD_ALERT_WEBHOOK_URL="",
            HEALTHCHECK_PING_URL="",
            SMTP_PASSWORD="",
        ),
    )
    with sessionmaker(db_engine)() as session:
        session.add(
            Secret(
                user_id=OWNER_ID,
                name="llm_api_key",
                value_enc=crypto.encrypt(b"database-llm-token"),
            )
        )
        session.commit()

    response = client.get("/api/v1/settings/secrets")

    assert response.status_code == 200
    payload = {item["name"]: item for item in response.json()}
    assert payload["llm_api_key"] == {"name": "llm_api_key", "is_set": True, "source": "db"}
    assert payload["notion_token"]["source"] == "env"
    assert "database-llm-token" not in response.text
    assert "environment-notion-token" not in response.text


def test_put_secret_encrypts_and_returns_metadata_only(client: TestClient, db_engine) -> None:
    value = "very-private-google-secret"
    response = client.put("/api/v1/settings/secrets/google_client_secret", json={"value": value})

    assert response.status_code == 200
    assert response.json() == {
        "name": "google_client_secret",
        "is_set": True,
        "source": "db",
    }
    assert value not in response.text
    with sessionmaker(db_engine)() as session:
        row = session.get(Secret, (OWNER_ID, "google_client_secret"))
        audit = session.scalar(select(AuditEntry).where(AuditEntry.area == "secrets"))
        assert row is not None
        assert crypto.decrypt(row.value_enc) == value.encode()
        assert audit is not None
        assert value not in str(audit.after)


def test_secrets_api_rejects_agent_and_unsupported_names(
    client: TestClient,
) -> None:
    client.app.dependency_overrides[get_actor] = lambda: ActorContext("agent:assistant")
    forbidden = client.get("/api/v1/settings/secrets")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN_SCOPE"

    client.app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    unknown = client.put("/api/v1/settings/secrets/not-a-secret", json={"value": "hidden"})
    assert unknown.status_code == 404
    assert "hidden" not in unknown.text


def test_blank_secret_is_rejected_and_swagger_documents_write_only_input(
    client: TestClient,
) -> None:
    invalid = client.put("/api/v1/settings/secrets/llm_api_key", json={"value": "   "})
    schema = client.get("/api/openapi.json").json()
    operation = schema["paths"]["/api/v1/settings/secrets/{name}"]["put"]
    value_schema = schema["components"]["schemas"]["SecretSetIn"]["properties"]["value"]

    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.get("/api/docs").status_code == 200
    assert operation["summary"] == "Store an encrypted integration secret"
    assert value_schema["writeOnly"] is True
    assert "ErrorEnvelope" in str(operation["responses"]["403"])
