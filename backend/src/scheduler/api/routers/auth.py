"""Magic-link sign-in, the current session and session revocation (BE-03)."""

from __future__ import annotations

import ipaddress
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.auth import magic_link, passkey, sessions
from scheduler.config import get_env
from scheduler.constants import (
    API_PREFIX,
    PASSKEY_CHALLENGE_TTL_MIN,
    PASSKEY_COOKIE_NAME,
    SESSION_COOKIE_MAX_AGE_SEC,
    SESSION_COOKIE_NAME,
)
from scheduler.schemas.auth import (
    AcceptedOut,
    DisplayNameIn,
    LogoutOut,
    MagicLinkIn,
    MeOut,
    PasskeyLoginIn,
    PasskeyOut,
    PasskeyRegisterIn,
    SessionOut,
)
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


def _require_user(actor: ActorContext) -> None:
    """Passkey and profile management are user-only (04-backend-api §0.2)."""
    if actor.actor != "user":
        raise DomainError("FORBIDDEN_SCOPE", "Only the user can manage passkeys.", 403)


def _challenge_path() -> str:
    return f"{API_PREFIX}/auth"


def _set_challenge_cookie(response: Response, challenge: bytes) -> None:
    """Short-lived signed challenge; scoped to the auth routes."""
    response.set_cookie(
        key=PASSKEY_COOKIE_NAME,
        value=passkey.sign_challenge(challenge),
        max_age=PASSKEY_CHALLENGE_TTL_MIN * 60,
        httponly=True,
        secure=get_env().is_prod,
        samesite="lax",
        path=_challenge_path(),
    )


def _clear_challenge_cookie(response: Response) -> None:
    response.delete_cookie(PASSKEY_COOKIE_NAME, path=_challenge_path())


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
    except sessions.SessionTokenError as exc:
        # A dev process with no APP_SESSION_SECRET cannot sign anything; say so instead of
        # letting the request die as an anonymous 500 (D-94).
        raise DomainError("AUTH_NOT_CONFIGURED", str(exc), 500) from exc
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


@router.post(
    "/passkey/register/options",
    summary="Start passkey registration",
    description=(
        "Returns WebAuthn `PublicKeyCredentialCreationOptions` (as JSON, ready for "
        "`navigator.credentials.create`) and stores a signed five-minute challenge in the "
        "`webauthn_challenge` cookie. Requires a session; already-registered keys are excluded."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user can manage passkeys."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def passkey_register_options(
    response: Response,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    """Issue creation options and the matching challenge cookie."""
    _require_user(actor)
    challenge = passkey.new_challenge()
    options = passkey.registration_options(session, challenge)
    _set_challenge_cookie(response, challenge)
    return options


@router.post(
    "/passkey/register/verify",
    response_model=PasskeyOut,
    status_code=201,
    summary="Finish passkey registration",
    description=(
        "Verifies the browser's attestation against the challenge cookie, stores the credential "
        "with its label and returns metadata only. A tampered or expired challenge is 400; an "
        "authenticator that is already registered is 409."
    ),
    responses={
        201: {"description": "The passkey is registered."},
        400: {
            "model": ErrorEnvelope,
            "description": "The challenge or the attestation is invalid.",
        },
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user can manage passkeys."},
        409: {"model": ErrorEnvelope, "description": "This passkey is already registered."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def passkey_register_verify(
    payload: PasskeyRegisterIn,
    request: Request,
    response: Response,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PasskeyOut:
    """Persist one verified credential."""
    _require_user(actor)
    try:
        challenge = passkey.unsign_challenge(request.cookies.get(PASSKEY_COOKIE_NAME))
        summary = passkey.verify_registration(
            session, credential=payload.credential, name=payload.name, challenge=challenge
        )
    except passkey.ChallengeInvalid as exc:
        raise DomainError("PASSKEY_CHALLENGE_INVALID", str(exc), 400) from exc
    except passkey.RegistrationFailed as exc:
        raise DomainError("PASSKEY_INVALID", str(exc), 400) from exc
    except passkey.DuplicateCredential as exc:
        raise DomainError("CONFLICT_PASSKEY_EXISTS", str(exc), 409) from exc
    _clear_challenge_cookie(response)
    return PasskeyOut(
        id=summary.id,
        name=summary.name,
        created_at=summary.created_at,
        last_used_at=summary.last_used_at,
    )


@router.post(
    "/passkey/login/options",
    summary="Start passkey sign-in",
    description=(
        "Public endpoint returning WebAuthn `PublicKeyCredentialRequestOptions` with every "
        "registered credential as an allow-list, plus the signed five-minute challenge cookie."
    ),
    responses={
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def passkey_login_options(
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    """Issue assertion options for any visitor holding a registered passkey."""
    challenge = passkey.new_challenge()
    options = passkey.authentication_options(session, challenge)
    _set_challenge_cookie(response, challenge)
    return options


@router.post(
    "/passkey/login/verify",
    response_model=MeOut,
    summary="Finish passkey sign-in",
    description=(
        "Verifies the assertion, advances the stored signature counter and issues the same "
        "30-day sliding `sid` cookie as magic-link sign-in. Unknown credentials are 401, as are "
        "tampered challenges (400 for a missing or expired cookie)."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The challenge is missing or expired."},
        401: {
            "model": ErrorEnvelope,
            "description": "The passkey is unknown or the assertion is invalid.",
        },
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def passkey_login_verify(
    payload: PasskeyLoginIn,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> MeOut:
    """Exchange a verified assertion for a session cookie."""
    try:
        challenge = passkey.unsign_challenge(request.cookies.get(PASSKEY_COOKIE_NAME))
        passkey.verify_login(session, credential=payload.credential, challenge=challenge)
    except passkey.ChallengeInvalid as exc:
        raise DomainError("PASSKEY_CHALLENGE_INVALID", str(exc), 400) from exc
    except passkey.UnknownCredential as exc:
        raise DomainError("PASSKEY_UNKNOWN", str(exc), 401) from exc
    except passkey.AuthenticationFailed as exc:
        raise DomainError("PASSKEY_INVALID", str(exc), 401) from exc
    raw_token = sessions.create(
        session,
        user_agent=request.headers.get("user-agent"),
        ip=_client_ip(request),
    )
    _clear_challenge_cookie(response)
    _set_session_cookie(response, raw_token)
    try:
        return auth_service.profile(session)
    except auth_service.OwnerMissing as exc:
        raise DomainError("OWNER_NOT_SEEDED", str(exc), 500) from exc


@router.get(
    "/passkeys",
    response_model=list[PasskeyOut],
    summary="List registered passkeys",
    description="Returns each passkey's label, creation time and last use; never key material.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user can manage passkeys."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_passkeys(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> list[PasskeyOut]:
    """List the owner's passkeys newest first."""
    _require_user(actor)
    return [
        PasskeyOut(
            id=item.id,
            name=item.name,
            created_at=item.created_at,
            last_used_at=item.last_used_at,
        )
        for item in passkey.list_passkeys(session)
    ]


@router.delete(
    "/passkeys/{passkey_id}",
    status_code=204,
    response_class=Response,
    summary="Delete a passkey",
    description=(
        "Removes one registered passkey. Deleting the last one is refused with 409 "
        "`LAST_LOGIN_METHOD` when SMTP is not configured, because no other sign-in method would "
        "remain apart from `scheduler-cli login-link`."
    ),
    responses={
        204: {"description": "The passkey is deleted."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user can manage passkeys."},
        404: {"model": ErrorEnvelope, "description": "No such passkey exists."},
        409: {"model": ErrorEnvelope, "description": "Refusing to remove the last login method."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def delete_passkey(
    passkey_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Delete one credential, guarding the last remaining login method."""
    _require_user(actor)
    if passkey.passkey_count(session) <= 1 and not auth_service.email_login_possible():
        raise DomainError(
            "LAST_LOGIN_METHOD",
            "Configure SMTP before removing the last passkey.",
            409,
        )
    if not passkey.delete_passkey(session, passkey_id):
        raise DomainError("PASSKEY_NOT_FOUND", "No such passkey exists.", 404)
    return Response(status_code=204)


@router.patch(
    "/me",
    response_model=MeOut,
    summary="Rename the owner",
    description=(
        "Changes the display name shown across the app and records an audit entry with the "
        "previous value."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The display name is blank or too long."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user can edit the profile."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def update_me(
    payload: DisplayNameIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> MeOut:
    """Rename the single owner account."""
    _require_user(actor)
    try:
        return auth_service.rename(actor, session, display_name=payload.display_name)
    except auth_service.OwnerMissing as exc:
        raise DomainError("OWNER_NOT_SEEDED", str(exc), 500) from exc
