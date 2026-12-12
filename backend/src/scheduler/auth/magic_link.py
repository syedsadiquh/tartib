"""Single-use magic-link tokens (BE-03).

A link is a random token whose HMAC is stored with a 15-minute expiry. Minting is
silent: the API answers 202 whether or not the submitted address is the owner's, so an
attacker cannot probe the account. Verification marks the row used before the session
cookie is issued, which makes a replayed link fail.
"""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.auth.sessions import hash_token
from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import (
    AUTH_TOKEN_BYTES,
    MAGIC_LINK_REQUESTS_PER_HOUR,
    MAGIC_LINK_TTL_MIN,
    RATE_LIMIT_WINDOW_MIN,
)
from scheduler.integrations.email import (
    NOT_CONFIGURED_MESSAGE,
    EmailNotConfigured,
    send_magic_link,
)
from scheduler.models import OWNER_ID, MagicLink, UserAccount

logger = logging.getLogger(__name__)


class RateLimited(RuntimeError):
    """More magic-link requests than the rolling-hour allowance."""


def _mint(session: Session) -> str:
    token = secrets.token_urlsafe(AUTH_TOKEN_BYTES)
    session.add(
        MagicLink(
            user_id=OWNER_ID,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(minutes=MAGIC_LINK_TTL_MIN),
        )
    )
    return token


def _owner_email(session: Session) -> str | None:
    owner = session.get(UserAccount, OWNER_ID)
    return owner.email if owner is not None else None


def raise_if_rate_limited(session: Session) -> None:
    """Count owner links minted in the rolling window; there is no second store."""
    window_start = now() - timedelta(minutes=RATE_LIMIT_WINDOW_MIN)
    recent = session.scalar(
        select(func.count()).select_from(MagicLink).where(MagicLink.created_at >= window_start)
    )
    if (recent or 0) >= MAGIC_LINK_REQUESTS_PER_HOUR:
        raise RateLimited("Too many magic-link requests; try again in an hour.")


def create(session: Session, *, email: str) -> str | None:
    """Mint a link only when the address belongs to the owner; never raise for a mismatch."""
    owner = _owner_email(session)
    if owner is None or owner.strip().casefold() != email.strip().casefold():
        return None
    return _mint(session)


def request_link(session: Session, *, email: str) -> None:
    """Rate-limit, mint and email one link; silence is the point (the API always answers 202)."""
    raise_if_rate_limited(session)
    token = create(session, email=email)
    if token is None:
        return
    try:
        send_magic_link(email.strip(), verify_url(token), session=session)
    except EmailNotConfigured:
        logger.warning(NOT_CONFIGURED_MESSAGE)
    except Exception:
        # A delivery failure must not reveal that the address matched.
        logger.error("magic-link delivery failed")


def create_for_owner(session: Session) -> str:
    """Mint a link for the configured owner (``scheduler-cli login-link``)."""
    if _owner_email(session) is None:
        raise LookupError("the owner row does not exist; run `scheduler-cli seed` first")
    return _mint(session)


def verify_url(token: str) -> str:
    """Absolute verification URL the owner clicks; APP_BASE_URL is the web origin."""
    return f"{get_env().APP_BASE_URL.rstrip('/')}/api/v1/auth/magic-link/verify?token={token}"


def consume(session: Session, token: str) -> bool:
    """Mark a valid, unused, unexpired link used and report whether it was."""
    row = session.scalar(
        select(MagicLink).where(MagicLink.token_hash == hash_token(token)).with_for_update()
    )
    if row is None or row.used_at is not None:
        return False
    current = now()
    if row.expires_at <= current:
        return False
    row.used_at = current
    return True
