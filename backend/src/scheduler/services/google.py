"""Connect, report and disconnect the owner's Google account (IN-02, SET-1).

The router owns HTTP; this module owns the rules: a CSRF state lives ten minutes,
a re-connect keeps a refresh token Google chose not to re-issue, and every write
is audited without recording a token (NFR-6).
"""

from __future__ import annotations

import contextlib
from datetime import timedelta
from secrets import token_urlsafe
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import API_PREFIX, AUTH_TOKEN_BYTES, OAUTH_STATE_TTL_MIN
from scheduler.integrations.crypto import encrypt
from scheduler.integrations.google import oauth
from scheduler.integrations.google.oauth import GoogleAuthError
from scheduler.models import OWNER_ID, GoogleAccount, OAuthState
from scheduler.schemas.google import GoogleConnectOut, GoogleStatusOut
from scheduler.services import audit, calendar_watch, jobs
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

#: ``google_account.id`` is fixed to this value by the data model (§2.3).
GOOGLE_ACCOUNT_ID = 1
CALLBACK_PATH = f"{API_PREFIX}/google/callback"
#: Base64url characters in one PKCE verifier (RFC 7636 allows 43–128).
PKCE_VERIFIER_CHARS = 64


class GoogleValidationError(ValueError):
    """A request reached the Google service but violates a connection rule."""

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        status: int = 422,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status = status


def redirect_uri(session: Session) -> str:
    """SET-1: the configurable redirect URI, defaulting to this app's callback."""
    configured = get_settings(session).google.redirect_uri
    if configured:
        return configured
    return f"{get_env().APP_BASE_URL.rstrip('/')}{CALLBACK_PATH}"


def _purge_expired_states(session: Session) -> None:
    """Drop abandoned handshakes so the table does not grow a row per click."""
    cutoff = now() - timedelta(minutes=OAUTH_STATE_TTL_MIN)
    session.execute(delete(OAuthState).where(OAuthState.created_at < cutoff))


def start(actor: ActorContext, session: Session) -> GoogleConnectOut:
    """Mint a PKCE state, remember its verifier and return the consent URL."""
    del actor  # reads only; nothing to attribute until the callback writes
    _purge_expired_states(session)
    state = token_urlsafe(AUTH_TOKEN_BYTES)
    verifier = token_urlsafe(PKCE_VERIFIER_CHARS)
    session.add(OAuthState(state=state, code_verifier=verifier))
    session.flush()
    url = oauth.authorize_url(
        session,
        redirect_uri=redirect_uri(session),
        state=state,
        code_verifier=verifier,
    )
    return GoogleConnectOut(auth_url=url)


def complete(actor: ActorContext, session: Session, *, state: str, code: str) -> str:
    """Finish the handshake: verify the state, store the tokens, return the account email."""
    row = session.get(OAuthState, state)
    if row is None:
        raise GoogleValidationError(
            "OAUTH_STATE_INVALID",
            "This authorization link is unknown or was already used; start again.",
            status=400,
        )
    age = now() - row.created_at
    if age > timedelta(minutes=OAUTH_STATE_TTL_MIN):
        session.delete(row)
        raise GoogleValidationError(
            "OAUTH_STATE_EXPIRED",
            "This authorization link expired; start the connection again.",
            status=400,
        )

    client_id, client_secret = oauth.client_credentials(session)
    tokens = oauth.exchange_code(
        code,
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri(session),
        state=state,
        code_verifier=row.code_verifier,
    )

    existing = oauth.account(session)
    previous_email = existing.email if existing is not None else None
    if existing is None:
        if not tokens.refresh_token:
            raise GoogleAuthError("Google did not return a refresh token; try re-authorizing")
        session.add(
            GoogleAccount(
                id=GOOGLE_ACCOUNT_ID,
                user_id=OWNER_ID,
                email=tokens.email,
                scopes=list(tokens.scopes),
                refresh_token_enc=encrypt(tokens.refresh_token.encode("utf-8")),
                access_token_enc=encrypt(tokens.access_token.encode("utf-8")),
                access_expires_at=tokens.expires_at,
                status="connected",
                connected_at=now(),
                last_ok_at=now(),
            )
        )
    else:
        if tokens.refresh_token:
            existing.refresh_token_enc = encrypt(tokens.refresh_token.encode("utf-8"))
        existing.email = tokens.email
        existing.scopes = list(tokens.scopes)
        existing.access_token_enc = encrypt(tokens.access_token.encode("utf-8"))
        existing.access_expires_at = tokens.expires_at
        existing.status = "connected"
        existing.last_error = None
        existing.last_ok_at = now()

    session.delete(row)
    jobs.enqueue(session, "discover_calendars", dedupe_key="discover_calendars")
    audit.record(
        actor,
        session,
        "google",
        "connect",
        {"email": previous_email} if previous_email is not None else None,
        {"email": tokens.email, "scopes": list(tokens.scopes)},
    )
    session.flush()
    return tokens.email


def status_payload(session: Session) -> GoogleStatusOut:
    """SET-1 token health: identity, scopes, expiry and the last failure, never a token."""
    row = oauth.account(session)
    uri = redirect_uri(session)
    if row is None:
        return GoogleStatusOut(connected=False, redirect_uri=uri)
    return GoogleStatusOut(
        connected=row.status == "connected",
        email=row.email,
        scopes=list(row.scopes),
        status=row.status,
        token_expires_at=row.access_expires_at,
        last_ok_at=row.last_ok_at,
        last_error=row.last_error,
        redirect_uri=uri,
    )


def disconnect(actor: ActorContext, session: Session, *, confirm: bool) -> None:
    """Revoke the grant at Google (best effort), drop the row and audit the removal."""
    row = oauth.account(session)
    if row is None:
        raise GoogleValidationError(
            "GOOGLE_NOT_CONNECTED", "No Google account is connected.", status=404
        )
    if not confirm:
        raise GoogleValidationError(
            "CONFIRM_REQUIRED",
            "Disconnecting drops the stored tokens; confirm to proceed.",
            {"email": row.email},
            status=409,
        )
    with contextlib.suppress(GoogleAuthError):
        oauth.revoke(oauth.decrypt_token(row.refresh_token_enc))
    # IN-15 step 5: the account is leaving, so its push channels stop ringing too.
    calendar_watch.stop_all(actor, session)
    audit.record(
        actor,
        session,
        "google",
        "disconnect",
        {"email": row.email, "scopes": list(row.scopes)},
        None,
    )
    session.delete(row)
    session.flush()
