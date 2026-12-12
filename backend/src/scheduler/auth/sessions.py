"""Browser sessions with HMAC-hashed tokens and sliding expiry (BE-03).

Only the HMAC of the cookie token is stored, so a database dump cannot be replayed as
a login. ``APP_SESSION_SECRET`` signs both session and magic-link tokens; without it
the auth layer refuses to mint anything rather than falling back to an unkeyed hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import (
    AUTH_TOKEN_BYTES,
    SESSION_REFRESH_AFTER_DAYS,
    SESSION_TTL_DAYS,
)
from scheduler.models import OWNER_ID, AuthSession


class SessionTokenError(RuntimeError):
    """Tokens cannot be signed or verified because the session secret is missing."""


def _hmac_key() -> bytes:
    secret = get_env().APP_SESSION_SECRET
    if not secret:
        raise SessionTokenError("APP_SESSION_SECRET is required to sign auth tokens")
    return secret.encode("utf-8")


def hash_token(token: str) -> bytes:
    """Keyed digest stored in ``auth_session.token_hash`` / ``magic_link.token_hash``."""
    return hmac.new(_hmac_key(), token.encode("utf-8"), hashlib.sha256).digest()


def create(
    session: Session,
    *,
    user_agent: str | None = None,
    ip: str | None = None,
) -> str:
    """Insert a 30-day session and return the raw cookie token exactly once."""
    token = secrets.token_urlsafe(AUTH_TOKEN_BYTES)
    current = now()
    session.add(
        AuthSession(
            user_id=OWNER_ID,
            token_hash=hash_token(token),
            user_agent=user_agent,
            ip=ip,
            last_seen_at=current,
            expires_at=current + timedelta(days=SESSION_TTL_DAYS),
        )
    )
    return token


def resolve(session: Session, token: str) -> AuthSession | None:
    """Return the live session for a cookie token, sliding it after a day of idle."""
    row = session.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_token(token)).with_for_update()
    )
    if row is None or row.revoked_at is not None:
        return None
    current = now()
    if row.expires_at <= current:
        return None
    if current - row.last_seen_at >= timedelta(days=SESSION_REFRESH_AFTER_DAYS):
        row.last_seen_at = current
        row.expires_at = current + timedelta(days=SESSION_TTL_DAYS)
    return row


def revoke(session: Session, row: AuthSession) -> None:
    """Mark a session unusable; already-revoked sessions keep their first timestamp."""
    if row.revoked_at is None:
        row.revoked_at = now()
