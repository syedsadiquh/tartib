"""Account profile and session administration for the auth API (BE-03)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.auth import sessions
from scheduler.integrations.email import is_configured as email_is_configured
from scheduler.models import OWNER_ID, AuthSession, GoogleAccount, PasskeyCredential, UserAccount
from scheduler.schemas.auth import MeOut, SessionOut
from scheduler.services import audit
from scheduler.services.actor import ActorContext


class OwnerMissing(RuntimeError):
    """The single owner row has not been seeded, so no profile exists."""


def email_login_possible() -> bool:
    """Whether a magic link can reach the owner, i.e. SMTP has a host."""
    return email_is_configured()


def profile(session: Session) -> MeOut:
    """Email, display name and the two shell flags, without any credential material."""
    owner = session.get(UserAccount, OWNER_ID)
    if owner is None:
        raise OwnerMissing("The owner account has not been seeded.")
    has_passkey = session.scalar(
        select(PasskeyCredential.id).where(PasskeyCredential.user_id == OWNER_ID).limit(1)
    )
    google_status = session.scalar(
        select(GoogleAccount.status).where(GoogleAccount.user_id == OWNER_ID)
    )
    return MeOut(
        email=owner.email,
        display_name=owner.display_name,
        has_passkey=has_passkey is not None,
        google_connected=google_status == "connected",
    )


def live_sessions(session: Session, *, current_id: UUID | None) -> list[SessionOut]:
    """Unrevoked, unexpired sessions newest first, with the caller's own one marked."""
    rows = session.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == OWNER_ID,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > func.now(),
        )
        .order_by(AuthSession.created_at.desc())
    ).all()
    return [
        SessionOut(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            user_agent=row.user_agent,
            ip=row.ip,
            current=row.id == current_id,
        )
        for row in rows
    ]


def revoke_session(session: Session, session_id: UUID) -> bool:
    """Revoke one live session; returns False when no such session exists."""
    row = session.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == OWNER_ID,
            AuthSession.revoked_at.is_(None),
        )
    )
    if row is None:
        return False
    sessions.revoke(session, row)
    return True


def rename(actor: ActorContext, session: Session, *, display_name: str) -> MeOut:
    """Change the owner's display name and audit the before/after snapshot (SET-14)."""
    owner = session.get(UserAccount, OWNER_ID)
    if owner is None:
        raise OwnerMissing("The owner account has not been seeded.")
    previous = owner.display_name
    owner.display_name = display_name.strip()
    audit.record(
        actor,
        session,
        "auth",
        "rename",
        {"display_name": previous},
        {"display_name": owner.display_name},
    )
    return profile(session)
