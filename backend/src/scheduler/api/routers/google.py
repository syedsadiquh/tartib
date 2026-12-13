"""Google account connection endpoints (IN-02, SET-1)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.responses import Response

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope, Forbidden
from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import (
    API_PREFIX,
    GOOGLE_WATCH_SYNC_DELAY_SEC,
)
from scheduler.schemas.google import GoogleConnectOut, GoogleDisconnectIn, GoogleStatusOut
from scheduler.services import calendar_watch, jobs
from scheduler.services import google as google_service
from scheduler.services.actor import ActorContext
from scheduler.services.google import GoogleAuthError

router = APIRouter(prefix=f"{API_PREFIX}/google", tags=["google"])


def _require_user(actor: ActorContext) -> None:
    if actor.actor != "user":
        raise Forbidden("FORBIDDEN_SCOPE", "Only the user can manage the Google connection.")


def _validation_error(error: google_service.GoogleValidationError) -> DomainError:
    return DomainError(error.code, error.message, error.status, error.details)


def _settings_url(params: dict[str, str]) -> str:
    base = f"{get_env().APP_BASE_URL.rstrip('/')}/settings/google"
    query = google_service.oauth.query_string(params)
    return f"{base}?{query}" if query else base


@router.post(
    "/connect",
    response_model=GoogleConnectOut,
    summary="Start the Google authorization flow",
    description=(
        "Creates a single-use `state` (valid ten minutes) with a PKCE verifier and returns the "
        "Google consent URL. The browser navigates there; the callback finishes the handshake. "
        "Requires the Google client id and secret to be configured (environment or Settings → "
        "Secrets)."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may connect Google."},
        503: {"model": ErrorEnvelope, "description": "Google client credentials are not set."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def connect(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> GoogleConnectOut:
    """Return the consent URL for the configured Google client."""
    _require_user(actor)
    try:
        return google_service.start(actor, session)
    except GoogleAuthError as exc:
        raise DomainError("GOOGLE_NOT_CONFIGURED", exc.reason, exc.status) from exc


@router.get(
    "/callback",
    summary="Finish the Google authorization flow",
    description=(
        "Verifies `state` (single use, ten minutes), exchanges the code, stores the tokens "
        "encrypted and redirects to the settings screen with `?connected=1` or `?error=<code>`. "
        "This route is the redirect target, so it authenticates through the state alone."
    ),
    response_class=RedirectResponse,
    responses={
        302: {"description": "Redirect back to the settings screen."},
        400: {"model": ErrorEnvelope, "description": "The state is unknown, used or expired."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def callback(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    state: Annotated[str, Query(description="OAuth state minted by `POST /connect`.")],
    code: Annotated[str | None, Query(description="Authorization code from Google.")] = None,
    error: Annotated[str | None, Query(description="Google error code, if consent failed.")] = None,
) -> Response:
    """Complete the handshake and bounce the browser back to the settings screen."""
    del request
    if error is not None:
        return RedirectResponse(_settings_url({"error": error}), status_code=302)
    if not code:
        return RedirectResponse(_settings_url({"error": "missing_code"}), status_code=302)
    actor = ActorContext("user")
    try:
        google_service.complete(actor, session, state=state, code=code)
    except google_service.GoogleValidationError as exc:
        return RedirectResponse(_settings_url({"error": exc.code.lower()}), status_code=302)
    except GoogleAuthError:
        return RedirectResponse(_settings_url({"error": "exchange_failed"}), status_code=302)
    return RedirectResponse(_settings_url({"connected": "1"}), status_code=302)


@router.get(
    "/status",
    response_model=GoogleStatusOut,
    summary="Report the Google connection",
    description=(
        "SET-1 token health: whether an account is connected, its address, granted scopes, the "
        "access-token expiry, when it last worked and the last error. Tokens are never returned."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may read the connection."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def status(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> GoogleStatusOut:
    """Return the connection's identity and token health."""
    _require_user(actor)
    return google_service.status_payload(session)


@router.post(
    "/disconnect",
    status_code=204,
    summary="Disconnect the Google account",
    description=(
        "Revokes the grant at Google (best effort), deletes the stored tokens and audits the "
        "removal. Requires `confirm: true`; without it the API answers 409 `CONFIRM_REQUIRED`. "
        "Scheduled events already written to Google are left in place — the owner chooses "
        "separately whether to delete them (IN-05)."
    ),
    responses={
        204: {"description": "The connection was removed."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may disconnect Google."},
        404: {"model": ErrorEnvelope, "description": "No Google account is connected."},
        409: {"model": ErrorEnvelope, "description": "The confirmation flag is missing."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def disconnect(
    payload: GoogleDisconnectIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Drop the stored Google credentials after an explicit confirmation."""
    _require_user(actor)
    try:
        google_service.disconnect(actor, session, confirm=payload.confirm)
    except google_service.GoogleValidationError as exc:
        raise _validation_error(exc) from exc
    return Response(status_code=204)


# --- IN-15: Google push notifications --------------------------------------------

#: Headers Google sends on every push notification.
CHANNEL_ID_HEADER = "X-Goog-Channel-ID"
CHANNEL_TOKEN_HEADER = "X-Goog-Channel-Token"
RESOURCE_STATE_HEADER = "X-Goog-Resource-State"
#: The one-time handshake Google sends right after ``events.watch`` succeeds.
HANDSHAKE_STATE = "sync"
#: States that mean "the resource moved — go read it".
CHANGED_STATES = {"exists", "not_exists"}


@router.post(
    "/webhook",
    status_code=200,
    summary="Receive a Google push notification",
    description=(
        "Public endpoint called by Google, not by a browser: it authenticates through the "
        "channel id and the token we sent with `events.watch`, so it takes no session. An "
        "unknown channel, a stopped channel and a bad token all answer 404 and queue "
        "nothing — Google must learn nothing about which check failed. The `sync` handshake "
        "answers 200 only; `exists`/`not_exists` queue a debounced per-calendar sync and "
        "answer immediately, because Google retries slow endpoints."
    ),
    responses={
        200: {"description": "Notification accepted (or ignored)."},
        404: {"model": ErrorEnvelope, "description": "Unknown channel or bad token."},
    },
)
def webhook(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Queue a per-calendar sync when Google says something changed."""
    calendar = calendar_watch.calendar_for_notification(
        session,
        request.headers.get(CHANNEL_ID_HEADER, ""),
        request.headers.get(CHANNEL_TOKEN_HEADER),
    )
    if calendar is None:
        raise DomainError("CHANNEL_NOT_FOUND", "Unknown notification channel.", 404)
    state = request.headers.get(RESOURCE_STATE_HEADER, "")
    if state in CHANGED_STATES:
        jobs.enqueue(
            session,
            "sync_calendar",
            {"calendar_id": str(calendar.id)},
            run_after=now() + timedelta(seconds=GOOGLE_WATCH_SYNC_DELAY_SEC),
            dedupe_key=f"sync:{calendar.id}",
        )
    return Response(status_code=200)
