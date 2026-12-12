"""Encrypted secret persistence with allow-listed environment fallbacks."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.config import get_env
from scheduler.integrations.crypto import SecretDecryptionError, decrypt, encrypt
from scheduler.models import OWNER_ID, Secret
from scheduler.schemas.secrets import SecretStatusOut
from scheduler.services import audit
from scheduler.services.actor import ActorContext

SECRET_ENV_VARS: dict[str, str] = {
    "google_client_id": "GOOGLE_CLIENT_ID",
    "google_client_secret": "GOOGLE_CLIENT_SECRET",
    "notion_token": "NOTION_TOKEN",
    "llm_api_key": "LLM_API_KEY",
    "vapid_private_key": "VAPID_PRIVATE_KEY",
    "discord_webhook": "DISCORD_ALERT_WEBHOOK_URL",
    "healthcheck_url": "HEALTHCHECK_PING_URL",
    "smtp_password": "SMTP_PASSWORD",
}
SecretSource = Literal["db", "env", "none"]


class UnknownSecretError(ValueError):
    """The requested secret name is not part of the supported allow-list."""


def _validate_name(name: str) -> None:
    if name not in SECRET_ENV_VARS:
        raise UnknownSecretError(name)


def _env_value(name: str) -> str | None:
    value = getattr(get_env(), SECRET_ENV_VARS[name])
    return value or None


def _stored_value(row: Secret | None) -> str | None:
    if row is None:
        return None
    try:
        return decrypt(row.value_enc).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SecretDecryptionError("Stored secret is not valid UTF-8") from exc


def get(session: Session, name: str) -> str | None:
    """Return a decrypted DB value, falling back to its explicitly mapped environment value."""
    _validate_name(name)
    row = session.get(Secret, (OWNER_ID, name))
    value = _stored_value(row)
    return value if value is not None else _env_value(name)


def list_status(session: Session) -> list[SecretStatusOut]:
    """List supported names and their source without decrypting or returning values."""
    names = session.scalars(select(Secret.name).where(Secret.user_id == OWNER_ID)).all()
    stored_names = {name for name in names}
    result: list[SecretStatusOut] = []
    for name in sorted(SECRET_ENV_VARS):
        source: SecretSource = (
            "db" if name in stored_names else "env" if _env_value(name) is not None else "none"
        )
        result.append(SecretStatusOut(name=name, is_set=source != "none", source=source))
    return result


def _redact(value: str | None) -> str | None:
    if value is None:
        return None
    return "••••" + (value[-4:] if len(value) > 4 else "")


def set(actor: ActorContext, session: Session, name: str, value: str) -> SecretStatusOut:
    """Encrypt and upsert one allow-listed secret, auditing only redacted values."""
    _validate_name(name)
    if not value.strip():
        raise ValueError("secret value must not be blank")

    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
        {"name": f"secret:{name}"},
    )
    existing = session.scalar(
        select(Secret).where(Secret.user_id == OWNER_ID, Secret.name == name).with_for_update()
    )
    before_value = _stored_value(existing) if existing is not None else _env_value(name)
    encrypted = encrypt(value.encode("utf-8"))
    statement = insert(Secret).values(
        user_id=OWNER_ID,
        name=name,
        value_enc=encrypted,
        updated_at=now(),
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=[Secret.user_id, Secret.name],
            set_={
                "value_enc": statement.excluded.value_enc,
                "updated_at": statement.excluded.updated_at,
            },
        )
    )
    audit.record(
        actor,
        session,
        "secrets",
        "set",
        {"value": _redact(before_value)} if before_value is not None else None,
        {"value": _redact(value)},
    )
    return SecretStatusOut(name=name, is_set=True, source="db")
