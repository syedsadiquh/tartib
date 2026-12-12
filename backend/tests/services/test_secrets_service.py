"""IN-01 allow-listed database secrets, environment fallbacks, and redacted audit."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.integrations.crypto as crypto
import scheduler.services.secrets as secrets_service
from scheduler.models import AuditEntry, Secret
from scheduler.services.actor import ActorContext
from scheduler.services.secrets import UnknownSecretError, get, list_status
from scheduler.services.secrets import set as set_secret


def test_database_secret_precedes_mapped_environment_fallback(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))
    monkeypatch.setattr(
        secrets_service,
        "get_env",
        lambda: SimpleNamespace(**{**_empty_env(), "GOOGLE_CLIENT_SECRET": "from-environment"}),
    )

    assert get(db_session, "google_client_secret") == "from-environment"
    set_secret(ActorContext("user"), db_session, "google_client_secret", "database-value")

    assert get(db_session, "google_client_secret") == "database-value"


def test_secret_set_encrypts_and_audits_only_a_redacted_value(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))
    monkeypatch.setattr(secrets_service, "get_env", lambda: SimpleNamespace(**_empty_env()))

    result = set_secret(
        ActorContext("agent:blocked"), db_session, "notion_token", "very-secret-value"
    )

    row = db_session.get(Secret, (secrets_service.OWNER_ID, "notion_token"))
    audit = db_session.scalar(select(AuditEntry).where(AuditEntry.area == "secrets"))
    assert result.source == "db"
    assert row is not None
    assert row.value_enc != b"very-secret-value"
    assert crypto.decrypt(row.value_enc) == b"very-secret-value"
    assert audit is not None
    assert audit.actor == "agent:blocked"
    assert audit.after == {"value": "••••alue"}
    assert "very-secret-value" not in str(audit.before)
    assert "very-secret-value" not in str(audit.after)


def test_secret_list_reports_sources_without_values(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))
    monkeypatch.setattr(
        secrets_service,
        "get_env",
        lambda: SimpleNamespace(**{**_empty_env(), "NOTION_TOKEN": "env-token"}),
    )
    set_secret(ActorContext("user"), db_session, "llm_api_key", "database-api-key")

    status = {item.name: item for item in list_status(db_session)}

    assert status["llm_api_key"].is_set is True
    assert status["llm_api_key"].source == "db"
    assert status["notion_token"].source == "env"
    assert status["discord_webhook"].source == "none"
    assert "database-api-key" not in str(status)
    assert "env-token" not in str(status)


def test_secret_reader_rejects_unknown_names(db_session: Session) -> None:
    with pytest.raises(UnknownSecretError):
        get(db_session, "unlisted_environment_key")


def test_database_secret_with_wrong_master_key_fails_closed(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))
    set_secret(ActorContext("user"), db_session, "llm_api_key", "database-api-key")
    wrong_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=wrong_key))

    with pytest.raises(crypto.SecretDecryptionError, match="cannot be decrypted"):
        get(db_session, "llm_api_key")


def _empty_env() -> dict[str, str]:
    return {
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "NOTION_TOKEN": "",
        "LLM_API_KEY": "",
        "VAPID_PRIVATE_KEY": "",
        "DISCORD_ALERT_WEBHOOK_URL": "",
        "HEALTHCHECK_PING_URL": "",
        "SMTP_PASSWORD": "",
    }
