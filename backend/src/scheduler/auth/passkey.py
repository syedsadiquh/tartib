"""WebAuthn passkey registration and sign-in (BE-04).

The challenge lives in a short-lived HMAC-signed cookie rather than the database: it is
only meaningful for the browser that asked for it, and losing it merely restarts the
ceremony. RP id and origin come from ``APP_BASE_URL`` so the passkey is bound to the
same host the web app is served from.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import options_to_json
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidRegistrationResponse,
)
from webauthn.helpers.structs import AuthenticatorTransport, PublicKeyCredentialDescriptor

from scheduler.clock import now
from scheduler.config import get_env
from scheduler.constants import (
    PASSKEY_CHALLENGE_BYTES,
    PASSKEY_CHALLENGE_TTL_MIN,
    PASSKEY_TIMEOUT_MS,
)
from scheduler.models import OWNER_ID, PasskeyCredential, UserAccount


class PasskeyError(RuntimeError):
    """Base class for passkey failures the API maps to a stable error code."""


class ChallengeInvalid(PasskeyError):
    """The challenge cookie is missing, tampered with, or older than five minutes."""


class RegistrationFailed(PasskeyError):
    """The browser's attestation did not verify against the stored challenge."""


class AuthenticationFailed(PasskeyError):
    """The assertion did not verify against the stored public key."""


class UnknownCredential(PasskeyError):
    """An assertion referenced a credential this account does not have."""


class DuplicateCredential(PasskeyError):
    """The authenticator is already registered."""


@dataclass(frozen=True, slots=True)
class PasskeySummary:
    """Metadata shown in Settings; never the public key or credential bytes."""

    id: UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None


def rp_id() -> str:
    """Relying-party id: the host of ``APP_BASE_URL`` without the port."""
    host = urlparse(get_env().APP_BASE_URL).hostname
    return host or "localhost"


def origin() -> str:
    """Exact origin the browser will report, scheme included."""
    return get_env().APP_BASE_URL.rstrip("/")


def new_challenge() -> bytes:
    """Fresh 32-byte challenge for one ceremony."""
    return secrets.token_bytes(PASSKEY_CHALLENGE_BYTES)


def sign_challenge(challenge: bytes) -> str:
    """``challenge.timestamp.signature``, all URL-safe, for the challenge cookie."""
    timestamp = str(int(now().timestamp()))
    payload = f"{_b64(challenge)}.{timestamp}"
    signature = hmac.new(_key(), payload.encode("ascii"), hashlib.sha256).digest()
    return f"{payload}.{_b64(signature)}"


def unsign_challenge(value: str | None) -> bytes:
    """Return the challenge bytes, rejecting tampering, staleness and future timestamps."""
    if not value:
        raise ChallengeInvalid("No passkey challenge is in progress.")
    try:
        encoded, timestamp, signature = value.split(".")
        issued = int(timestamp)
        expected = hmac.new(_key(), f"{encoded}.{timestamp}".encode("ascii"), hashlib.sha256)
        if not hmac.compare_digest(expected.digest(), _unb64(signature)):
            raise ChallengeInvalid("The passkey challenge is not valid.")
    except (ValueError, UnicodeEncodeError) as exc:
        raise ChallengeInvalid("The passkey challenge is not valid.") from exc
    age = int(now().timestamp()) - issued
    if age > PASSKEY_CHALLENGE_TTL_MIN * 60 or age < -60:
        raise ChallengeInvalid("The passkey challenge has expired; try again.")
    return _unb64(encoded)


def _key() -> bytes:
    secret = get_env().APP_SESSION_SECRET
    if not secret:
        raise ChallengeInvalid("APP_SESSION_SECRET is required to sign passkey challenges")
    return secret.encode("utf-8")


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _transports(values: list[str] | list[Any]) -> list[AuthenticatorTransport]:
    """Keep only transports the specification knows, as enum members."""
    allowed = {item.value for item in AuthenticatorTransport}
    return [AuthenticatorTransport(str(value)) for value in values if str(value) in allowed]


def _stored(session: Session) -> list[PasskeyCredential]:
    return list(
        session.scalars(
            select(PasskeyCredential)
            .where(PasskeyCredential.user_id == OWNER_ID)
            .order_by(PasskeyCredential.created_at.desc())
        ).all()
    )


def registration_options(session: Session, challenge: bytes) -> dict[str, Any]:
    """Creation options for the signed-in owner, excluding already-registered keys."""
    owner = session.get(UserAccount, OWNER_ID)
    if owner is None:
        raise RegistrationFailed("The owner account has not been seeded.")
    options = generate_registration_options(
        rp_id=rp_id(),
        rp_name="Tartib",
        user_id=OWNER_ID.bytes,
        user_name=owner.email,
        user_display_name=owner.display_name,
        challenge=challenge,
        timeout=PASSKEY_TIMEOUT_MS,
        # D-77: never invite an RSA credential. The library's default list includes
        # RSASSA-PKCS1-v1_5-SHA256, which would mint an RSA key pair we cannot rotate away from.
        supported_pub_key_algs=[
            COSEAlgorithmIdentifier.EDDSA,
            COSEAlgorithmIdentifier.ECDSA_SHA_256,
        ],
        exclude_credentials=[
            PublicKeyCredentialDescriptor(
                id=row.credential_id, transports=_transports(row.transports)
            )
            for row in _stored(session)
        ],
    )
    return json.loads(options_to_json(options))


def verify_registration(
    session: Session, *, credential: dict[str, Any], name: str, challenge: bytes
) -> PasskeySummary:
    """Verify attestation and persist one credential."""
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id(),
            expected_origin=origin(),
        )
    except (InvalidRegistrationResponse, ValueError, KeyError) as exc:
        raise RegistrationFailed("This authenticator could not be registered.") from exc

    response = credential.get("response") or {}
    transports = _transports(response.get("transports") or [])
    row = PasskeyCredential(
        user_id=OWNER_ID,
        credential_id=verified.credential_id,
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
        transports=[item.value for item in transports],
        name=name.strip(),
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise DuplicateCredential("This passkey is already registered.") from exc
    return PasskeySummary(
        id=row.id,
        name=row.name,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


def authentication_options(session: Session, challenge: bytes) -> dict[str, Any]:
    """Assertion options listing every registered credential."""
    options = generate_authentication_options(
        rp_id=rp_id(),
        challenge=challenge,
        timeout=PASSKEY_TIMEOUT_MS,
        allow_credentials=[
            PublicKeyCredentialDescriptor(
                id=row.credential_id, transports=_transports(row.transports)
            )
            for row in _stored(session)
        ],
    )
    return json.loads(options_to_json(options))


def verify_login(session: Session, *, credential: dict[str, Any], challenge: bytes) -> None:
    """Verify an assertion, then advance the stored signature counter."""
    try:
        raw_id = _unb64(str(credential["rawId"]))
    except (KeyError, ValueError) as exc:
        raise AuthenticationFailed("This sign-in attempt is malformed.") from exc
    row = session.scalar(
        select(PasskeyCredential)
        .where(
            PasskeyCredential.user_id == OWNER_ID,
            PasskeyCredential.credential_id == raw_id,
        )
        .with_for_update()
    )
    if row is None:
        raise UnknownCredential("This passkey is not registered.")
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id(),
            expected_origin=origin(),
            credential_public_key=row.public_key,
            credential_current_sign_count=row.sign_count,
        )
    except (InvalidAuthenticationResponse, ValueError, KeyError) as exc:
        raise AuthenticationFailed("This passkey could not be verified.") from exc
    row.sign_count = verified.new_sign_count
    row.last_used_at = now()


def list_passkeys(session: Session) -> list[PasskeySummary]:
    """Registered passkeys newest first."""
    return [
        PasskeySummary(
            id=row.id,
            name=row.name,
            created_at=row.created_at,
            last_used_at=row.last_used_at,
        )
        for row in _stored(session)
    ]


def passkey_count(session: Session) -> int:
    """How many passkeys exist, for the last-login-method rule."""
    return len(_stored(session))


def delete_passkey(session: Session, passkey_id: UUID) -> bool:
    """Delete one credential; the caller decides whether it was the last one."""
    row = session.scalar(
        select(PasskeyCredential).where(
            PasskeyCredential.id == passkey_id,
            PasskeyCredential.user_id == OWNER_ID,
        )
    )
    if row is None:
        return False
    session.delete(row)
    return True
