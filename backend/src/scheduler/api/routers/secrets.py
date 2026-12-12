"""User-only metadata and writes for encrypted integration secrets."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope, Forbidden, NotFound
from scheduler.constants import API_PREFIX
from scheduler.schemas.secrets import SecretSetIn, SecretStatusOut
from scheduler.services.actor import ActorContext
from scheduler.services.secrets import UnknownSecretError, list_status
from scheduler.services.secrets import set as set_secret

router = APIRouter(prefix=f"{API_PREFIX}/settings/secrets", tags=["secrets"])


def _require_user(actor: ActorContext) -> None:
    if actor.actor != "user":
        raise Forbidden("FORBIDDEN_SCOPE", "Only the user can access integration secrets.")


@router.get(
    "",
    summary="List configured integration secrets",
    description=(
        "Returns each supported secret name, whether it is configured, and whether its source "
        "is the encrypted database, an environment variable, or neither. Secret values are "
        "never returned."
    ),
    response_model=list[SecretStatusOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may view secret metadata."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def get_secret_statuses(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> list[SecretStatusOut]:
    """Return non-sensitive configured/source metadata for every supported secret."""
    _require_user(actor)
    return list_status(session)


@router.put(
    "/{name}",
    summary="Store an encrypted integration secret",
    description=(
        "Encrypts an allow-listed secret with `APP_ENCRYPTION_KEY`, stores it in PostgreSQL, "
        "and writes a redacted audit entry. The response contains only the name, configured "
        "state, and source; the submitted value is never returned."
    ),
    response_model=SecretStatusOut,
    responses={
        400: {"model": ErrorEnvelope, "description": "The secret value is blank or invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may change secrets."},
        404: {"model": ErrorEnvelope, "description": "The secret name is not supported."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def put_secret(
    name: str,
    payload: SecretSetIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SecretStatusOut:
    """Encrypt, store and audit one allow-listed secret without returning its value."""
    _require_user(actor)
    try:
        return set_secret(actor, session, name, payload.value.get_secret_value())
    except UnknownSecretError as exc:
        raise NotFound("SECRET_NOT_FOUND", "This secret name is not supported.") from exc
    except ValueError as exc:
        raise DomainError("INVALID_SECRET", str(exc), 400) from exc
