"""Google OAuth handshake, token refresh and revocation (IN-02, SET-1).

Everything that talks to Google lives here; the rules about *when* to connect,
refresh or disconnect live in :mod:`scheduler.services.google`. Each network call
sits behind a module-level seam (``_fetch_token``, ``_post_form``,
``_verify_id_token``, ``_refresh_credentials``) so the tests drive the real code
paths with recorded responses instead of patching a library.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from google_auth_oauthlib.flow import Flow
from sqlalchemy import select
from sqlalchemy.orm import Session

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import id_token as google_id_token
from google.oauth2.credentials import Credentials
from scheduler.clock import now
from scheduler.constants import TOKEN_REFRESH_LEAD_MIN
from scheduler.integrations.crypto import decrypt, encrypt
from scheduler.models import OWNER_ID, GoogleAccount
from scheduler.services import secrets

#: SET-1: read and write events plus list calendars; identity comes from openid/email.
SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/calendar",
    "openid",
    "email",
)

AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"  # noqa: S105 - public endpoint
REVOCATION_ENDPOINT = "https://oauth2.googleapis.com/revoke"
HTTP_TIMEOUT_SEC = 20.0
INVALID_GRANT = "invalid_grant"


class GoogleAuthError(RuntimeError):
    """Google refused the credentials; the owner must re-authorize (SET-1)."""

    def __init__(self, reason: str, *, status: int = 502) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status

    @property
    def invalid_grant(self) -> bool:
        """True when Google says the stored grant is dead, not merely unreachable."""
        return INVALID_GRANT in self.reason


@dataclass(frozen=True, slots=True)
class OAuthTokens:
    """One completed authorization: tokens, their expiry and the account identity."""

    access_token: str
    refresh_token: str | None
    expires_at: datetime
    scopes: tuple[str, ...]
    email: str


def client_config(client_id: str, client_secret: str) -> dict[str, Any]:
    """Build the installed-app client configuration google-auth expects."""
    return {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": AUTHORIZATION_ENDPOINT,
            "token_uri": TOKEN_ENDPOINT,
            "redirect_uris": ["http://localhost"],
        }
    }


def build_flow(
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    *,
    state: str,
    code_verifier: str,
) -> Flow:
    """Build a PKCE flow bound to the stored state and verifier."""
    return Flow.from_client_config(
        client_config(client_id, client_secret),
        scopes=list(SCOPES),
        redirect_uri=redirect_uri,
        state=state,
        code_verifier=code_verifier,
        autogenerate_code_verifier=False,
    )


def authorization_url(flow: Flow) -> str:
    """Return the consent URL; offline access plus consent yields a refresh token."""
    url, _state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    return str(url)


def _fetch_token(flow: Flow, code: str) -> None:
    """Exchange the authorization code (network seam)."""
    flow.fetch_token(code=code)


def _post_form(url: str, data: dict[str, str]) -> dict[str, Any]:
    """POST a form to Google and return the decoded JSON body (network seam)."""
    response = httpx.post(url, data=data, timeout=HTTP_TIMEOUT_SEC)
    if response.status_code >= 400:
        raise _error_from_response(response)
    payload = response.json()
    return payload if isinstance(payload, dict) else {}


def _error_from_response(response: httpx.Response) -> GoogleAuthError:
    reason = f"Google returned HTTP {response.status_code}"
    try:
        payload = response.json()
    except ValueError:
        return GoogleAuthError(reason, status=response.status_code)
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, str) and error:
            reason = error
    return GoogleAuthError(reason, status=response.status_code)


def _verify_id_token(raw: str, client_id: str) -> dict[str, Any]:
    """Verify the OpenID Connect identity token (network seam: fetches Google's keys)."""
    return google_id_token.verify_oauth2_token(raw, GoogleAuthRequest(), client_id)


def _refresh_credentials(credentials: Credentials) -> None:
    """Refresh an expired access token in place (network seam)."""
    credentials.refresh(GoogleAuthRequest())


def _aware(value: datetime | None) -> datetime:
    """Normalize google-auth's naive UTC expiry into an aware instant."""
    if value is None:
        return now()
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _naive(value: datetime | None) -> datetime | None:
    """google-auth compares ``expiry`` against a naive ``utcnow``; hand it naive UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def email_from_id_token(raw: str | None, client_id: str) -> str:
    """Return the connected account's address, refusing a token without one."""
    if not raw:
        raise GoogleAuthError("Google did not return an identity token")
    payload = _verify_id_token(raw, client_id)
    email = payload.get("email")
    if not isinstance(email, str) or not email:
        raise GoogleAuthError("Google identity token carried no email address")
    return email


def exchange_code(
    code: str,
    *,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    state: str,
    code_verifier: str,
) -> OAuthTokens:
    """Exchange an authorization code for tokens and the account identity."""
    flow = build_flow(
        client_id,
        client_secret,
        redirect_uri,
        state=state,
        code_verifier=code_verifier,
    )
    try:
        _fetch_token(flow, code)
    except Exception as exc:  # google-auth raises several unrelated types
        raise GoogleAuthError(f"Google rejected the authorization code: {exc}") from exc
    credentials = flow.credentials
    access_token = credentials.token
    if not access_token:
        raise GoogleAuthError("Google returned no access token")
    return OAuthTokens(
        access_token=access_token,
        refresh_token=credentials.refresh_token,
        expires_at=_aware(credentials.expiry),
        scopes=tuple(credentials.scopes or SCOPES),
        email=email_from_id_token(credentials.id_token, client_id),
    )


def refresh_access_token(refresh_token: str, client_id: str, client_secret: str) -> OAuthTokens:
    """Trade a refresh token for a new access token."""
    payload = _post_form(
        TOKEN_ENDPOINT,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise GoogleAuthError("Google returned no access token")
    expires_in = payload.get("expires_in")
    seconds = expires_in if isinstance(expires_in, int) else 0
    scopes = payload.get("scope")
    return OAuthTokens(
        access_token=access_token,
        refresh_token=None,
        expires_at=now() + timedelta(seconds=seconds),
        scopes=tuple(scopes.split(" ")) if isinstance(scopes, str) else SCOPES,
        email="",
    )


def revoke(token: str) -> None:
    """Ask Google to revoke a grant; a 400 means it was already dead."""
    try:
        response = httpx.post(
            REVOCATION_ENDPOINT,
            data={"token": token},
            timeout=HTTP_TIMEOUT_SEC,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as exc:
        raise GoogleAuthError(f"Google token revocation failed: {exc}") from exc
    if response.status_code >= 400 and response.status_code != 400:
        raise _error_from_response(response)


def client_credentials(session: Session) -> tuple[str, str]:
    """Return the configured client id/secret, preferring the encrypted store (D-56)."""
    client_id = secrets.get(session, "google_client_id")
    client_secret = secrets.get(session, "google_client_secret")
    missing = [
        name
        for name, value in (
            ("google_client_id", client_id),
            ("google_client_secret", client_secret),
        )
        if not value
    ]
    if missing:
        raise GoogleAuthError(
            "Google client credentials are not configured: " + ", ".join(missing),
            status=503,
        )
    assert client_id is not None and client_secret is not None  # noqa: S101 - narrowing
    return client_id, client_secret


def account(session: Session) -> GoogleAccount | None:
    """Return the connected Google account row, if any."""
    return session.scalar(select(GoogleAccount).where(GoogleAccount.user_id == OWNER_ID))


def _decrypt(value: bytes | None) -> str | None:
    if value is None:
        return None
    return decrypt(value).decode("utf-8")


def decrypt_token(value: bytes) -> str:
    """Return a stored token's plaintext for the revoke call."""
    return decrypt(value).decode("utf-8")


def get_credentials(session: Session) -> Credentials:
    """Return live credentials, refreshing and re-sealing the access token when it is stale.

    An ``invalid_grant`` marks the row ``revoked`` so the UI shows the re-authorize
    banner and the worker stops retrying a dead grant (SET-1, NFR-6).
    """
    row = account(session)
    if row is None:
        raise GoogleAuthError("Google Calendar is not connected", status=409)
    if row.status == "revoked":
        raise GoogleAuthError("Google authorization was revoked; reconnect in settings", status=409)

    client_id, client_secret = client_credentials(session)
    refresh_token = _decrypt(row.refresh_token_enc)
    if not refresh_token:
        raise GoogleAuthError("Stored Google refresh token is unreadable", status=409)
    credentials = Credentials(
        token=_decrypt(row.access_token_enc),
        refresh_token=refresh_token,
        token_uri=TOKEN_ENDPOINT,
        client_id=client_id,
        client_secret=client_secret,
        scopes=row.scopes,
        expiry=_naive(row.access_expires_at),
    )
    if credentials.valid:
        row.last_ok_at = now()
        return credentials

    lead = timedelta(minutes=TOKEN_REFRESH_LEAD_MIN)
    expires_at = _aware(row.access_expires_at)
    if expires_at - lead > now() and credentials.token:
        row.last_ok_at = now()
        return credentials

    try:
        _refresh_credentials(credentials)
    except RefreshError as exc:
        reason = str(exc)
        row.status = "revoked" if INVALID_GRANT in reason or "invalid_grant" in reason else "error"
        row.last_error = reason
        session.flush()
        raise GoogleAuthError(reason, status=409) from exc

    if not credentials.token:
        message = "Google returned no access token on refresh"
        row.status = "error"
        row.last_error = message
        session.flush()
        raise GoogleAuthError(message, status=502)

    row.access_token_enc = encrypt(credentials.token.encode("utf-8"))
    row.access_expires_at = _aware(credentials.expiry)
    row.status = "connected"
    row.last_error = None
    row.last_ok_at = now()
    session.flush()
    return credentials


def authorize_url(
    session: Session,
    *,
    redirect_uri: str,
    state: str,
    code_verifier: str,
) -> str:
    """Build the consent URL for the configured client."""
    client_id, client_secret = client_credentials(session)
    flow = build_flow(
        client_id,
        client_secret,
        redirect_uri,
        state=state,
        code_verifier=code_verifier,
    )
    return authorization_url(flow)


def query_string(params: dict[str, str]) -> str:
    """Encode the redirect parameters for the settings screen."""
    return urlencode(params)
