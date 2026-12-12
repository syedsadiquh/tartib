"""Magic-link sign-in, the current session and session revocation (BE-03)."""

from __future__ import annotations

import ipaddress
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.auth import magic_link, sessions
from scheduler.config import get_env
from scheduler.constants import API_PREFIX, SESSION_COOKIE_MAX_AGE_SEC, SESSION_COOKIE_NAME
from scheduler.schemas.auth import AcceptedOut, LogoutOut, MagicLinkIn, MeOut, SessionOut
from scheduler.services import auth as auth_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    """Cookie flags from 04-backend-api §0.2; ``Secure`` is added in production."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_COOKIE_MAX_AGE_SEC,
        httponly=True,
        secure=get_env().is_prod,
        samesite="lax",
        path="/",
    )


def _client_ip(request: Request) -> str | None:
    """Store a real address only; test transports and proxies may send a hostname."""
    if request.client is None:
        return None
    try:
        return str(ipaddress.ip_address(request.client.host))
    except ValueError:
        return None


@router.post(
    "/magic-link",
    status_code=202,
    response_model=AcceptedOut,
    summary="Request a magic sign-in link",
    description=(
        "Always answers `202` so the endpoint cannot be used to discover whether an address "
        "belongs to the account. When it does and SMTP is configured, a single-use link valid for "
        "15 minutes is emailed; otherwise the server log carries the console fallback line. At "
        "most five links are minted per rolling hour."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The address is malformed."},
        429: {
            "model": ErrorEnvelope,
            "description": "More than five links were requested this hour.",
        },
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def request_magic_link(
    payload: MagicLinkIn,
    session: Annotated[Session, Depends(get_session)],
) -> AcceptedOut:
    """Mint (and email) a sign-in link when the address is the owner's."""
    try:
        magic_link.request_link(session, email=payload.email)
    except magic_link.RateLimited as exc:
        raise DomainError("RATE_LIMITED", str(exc), 429) from exc
    return AcceptedOut()


@router.get(
    "/magic-link/verify",
    response_class=RedirectResponse,
    summary="Complete magic-link sign-in",
    description=(
        "Consumes the one-time token, creates a 30-day sliding session and redirects to the web "
        "app with the session cookie set. A reused, unknown or expired token returns 401."
    ),
    responses={
        303: {"description": "Session created; `Set-Cookie: sid=…` points at the web app root."},
        401: {
            "model": ErrorEnvelope,
            "description": "The link is unknown, already used, or expired.",
        },
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def verify_magic_link(
    token: str,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> RedirectResponse:
    """Exchange a valid link for a session cookie."""
    try:
        consumed = magic_link.consume(session, token)
        if not consumed:
            raise DomainError(
                "MAGIC_LINK_INVALID",
                "This sign-in link is invalid, already used, or expired.",
                401,
            )
        raw_token = sessions.create(
            session,
            user_agent=request.headers.get("user-agent"),
            ip=_client_ip(request),
        )
    except sessions.SessionTokenError as exc:
        raise DomainError("AUTH_NOT_CONFIGURED", str(exc), 500) from exc
    response = RedirectResponse(url=f"{get_env().APP_BASE_URL.rstrip('/')}/", status_code=303)
    _set_session_cookie(response, raw_token)
    return response


@router.get(
    "/me",
    response_model=MeOut,
    summary="Read the signed-in owner",
    description=(
        "Returns the owner's email and display name plus whether a passkey exists and whether "
        "Google is connected. Requires a session cookie (or an agent token, BE-21)."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def read_me(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> MeOut:
    """Describe the caller's account without exposing credentials."""
    del actor
    try:
        return auth_service.profile(session)
    except auth_service.OwnerMissing as exc:
        raise DomainError("OWNER_NOT_SEEDED", str(exc), 500) from exc


@router.post(
    "/logout",
    response_model=LogoutOut,
    summary="Sign out of this browser",
    description="Revokes the current session and clears its cookie. Repeating it is harmless.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def logout(
    request: Request,
    response: Response,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> LogoutOut:
    """Revoke the session the request arrived with."""
    del actor
    session_id = getattr(request.state, "auth_session_id", None)
    if session_id is not None:
        auth_service.revoke_session(session, session_id)
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return LogoutOut(logged_out=True)


@router.get(
    "/sessions",
    response_model=list[SessionOut],
    summary="List active sessions",
    description=(
        "Lists unrevoked, unexpired sessions newest first and marks the one making the request. "
        "Only token hashes exist server-side, so no secret is returned."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_sessions(
    request: Request,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> list[SessionOut]:
    """Return metadata for every live session."""
    del actor
    current_id = getattr(request.state, "auth_session_id", None)
    return auth_service.live_sessions(session, current_id=current_id)


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    response_class=Response,
    summary="Revoke one session",
    description=(
        "Revokes another browser's session by id. End the current session with "
        "`POST /auth/logout` instead. Unknown or already revoked ids return 404."
    ),
    responses={
        204: {"description": "The session is revoked and can no longer authenticate."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such live session exists."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def revoke_session(
    session_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Revoke one session belonging to the owner."""
    del actor
    if not auth_service.revoke_session(session, session_id):
        raise DomainError("SESSION_NOT_FOUND", "No such live session exists.", 404)
    return Response(status_code=204)
