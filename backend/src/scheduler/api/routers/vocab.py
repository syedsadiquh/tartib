"""Owner CRUD routes for the four stored field vocabularies."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.vocab import (
    VocabCreateIn,
    VocabItemOut,
    VocabListOut,
    VocabPatchIn,
    VocabReorderIn,
)
from scheduler.services import vocab
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["vocab"])


def _owner(actor: ActorContext) -> None:
    if actor.is_agent:
        raise DomainError("FORBIDDEN_SCOPE", "Vocabulary is available to the owner only.", 403)


def _domain(exc: vocab.VocabularyError) -> DomainError:
    return DomainError(exc.code, exc.message, exc.status, exc.details)


@router.get("/vocab/{kind}", response_model=VocabListOut, summary="List vocabulary options")
def get_vocab(
    kind: str,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> VocabListOut:
    _owner(actor)
    try:
        return VocabListOut(items=vocab.list_items(session, kind))
    except vocab.VocabularyError as exc:
        raise _domain(exc) from exc


@router.post(
    "/vocab/{kind}",
    response_model=VocabItemOut,
    status_code=201,
    summary="Add a vocabulary option",
    responses={
        404: {"model": ErrorEnvelope, "description": "Unsupported vocabulary kind."},
        409: {"model": ErrorEnvelope, "description": "Vocabulary key already exists."},
    },
)
def create_vocab(
    kind: str,
    payload: VocabCreateIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> VocabItemOut:
    _owner(actor)
    try:
        return vocab.create(actor, session, kind, payload)
    except vocab.VocabularyError as exc:
        raise _domain(exc) from exc


@router.patch(
    "/vocab/{kind}/{item_id}",
    response_model=VocabItemOut,
    summary="Rename or update a vocabulary option",
    responses={404: {"model": ErrorEnvelope, "description": "Vocabulary option not found."}},
)
def patch_vocab(
    kind: str,
    item_id: UUID,
    payload: VocabPatchIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> VocabItemOut:
    _owner(actor)
    try:
        return vocab.patch(actor, session, kind, item_id, payload)
    except vocab.VocabularyError as exc:
        raise _domain(exc) from exc


@router.delete(
    "/vocab/{kind}/{item_id}",
    summary="Remove or disable a vocabulary option",
    responses={
        404: {"model": ErrorEnvelope, "description": "Vocabulary option not found."},
        409: {"model": ErrorEnvelope, "description": "Vocabulary option is in use."},
    },
)
def delete_vocab(
    kind: str,
    item_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    disable: Annotated[bool, Query()] = False,
) -> dict[str, object]:
    _owner(actor)
    try:
        return vocab.delete(actor, session, kind, item_id, disable=disable)
    except vocab.VocabularyError as exc:
        raise _domain(exc) from exc


@router.post(
    "/vocab/{kind}/reorder",
    response_model=VocabListOut,
    summary="Set vocabulary order",
    responses={400: {"model": ErrorEnvelope, "description": "Order must include every item."}},
)
def reorder_vocab(
    kind: str,
    payload: VocabReorderIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> VocabListOut:
    _owner(actor)
    try:
        return VocabListOut(items=vocab.reorder(actor, session, kind, payload))
    except vocab.VocabularyError as exc:
        raise _domain(exc) from exc
