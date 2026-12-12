"""Owner settings, backup, precedence preview and audit endpoints (BE-19)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.settings import (
    AuditListOut,
    PrecedencePreviewIn,
    PrecedencePreviewOut,
    SettingsExportOut,
    SettingsImportIn,
    SettingsImportOut,
    SettingsOut,
    SettingsPatchIn,
    SettingsResetIn,
    SettingsSectionOut,
)
from scheduler.services import settings_admin
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["settings"])


def _owner(actor: ActorContext) -> None:
    if actor.is_agent:
        raise DomainError("FORBIDDEN_SCOPE", "Settings are available to the owner only.", 403)


def _domain(exc: settings_admin.SettingsAdminError) -> DomainError:
    return DomainError(exc.code, exc.message, exc.status, exc.details)


@router.get("/settings", response_model=SettingsOut, summary="Read all settings")
def get_settings(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SettingsOut:
    _owner(actor)
    return settings_admin.get_all(session)


@router.patch(
    "/settings/{section}",
    response_model=SettingsSectionOut,
    summary="Update a settings section",
    responses={
        404: {"model": ErrorEnvelope, "description": "Unknown settings section."},
        409: {"model": ErrorEnvelope, "description": "The settings version is stale."},
        422: {"model": ErrorEnvelope, "description": "The updated settings are invalid."},
    },
)
def patch_settings(
    section: str,
    payload: SettingsPatchIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SettingsSectionOut:
    _owner(actor)
    try:
        return settings_admin.patch(actor, session, section, payload)
    except settings_admin.SettingsAdminError as exc:
        raise _domain(exc) from exc


@router.post(
    "/settings/{section}/reset",
    response_model=SettingsSectionOut,
    summary="Reset one settings section",
    responses={409: {"model": ErrorEnvelope, "description": "Explicit confirmation is required."}},
)
def reset_settings(
    section: str,
    payload: SettingsResetIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SettingsSectionOut:
    _owner(actor)
    try:
        return settings_admin.reset(actor, session, section, payload)
    except settings_admin.SettingsAdminError as exc:
        raise _domain(exc) from exc


@router.get("/settings/export", response_model=SettingsExportOut, summary="Export settings")
def export_settings(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SettingsExportOut:
    _owner(actor)
    return settings_admin.export(session)


@router.post(
    "/settings/import",
    response_model=SettingsImportOut,
    summary="Preview or import settings",
    responses={422: {"model": ErrorEnvelope, "description": "The import document is invalid."}},
)
def import_settings(
    payload: SettingsImportIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SettingsImportOut:
    _owner(actor)
    try:
        return settings_admin.import_settings(actor, session, payload)
    except settings_admin.SettingsAdminError as exc:
        raise _domain(exc) from exc


@router.post(
    "/settings/precedence/preview",
    response_model=PrecedencePreviewOut,
    summary="Preview a precedence order",
    responses={422: {"model": ErrorEnvelope, "description": "The precedence order is invalid."}},
)
def preview_precedence(
    payload: PrecedencePreviewIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PrecedencePreviewOut:
    _owner(actor)
    try:
        return settings_admin.preview_precedence(session, payload.order)
    except settings_admin.SettingsAdminError as exc:
        raise _domain(exc) from exc


@router.get(
    "/audit",
    response_model=AuditListOut,
    summary="List settings and security audit history",
    responses={400: {"model": ErrorEnvelope, "description": "The audit cursor is invalid."}},
)
def get_audit(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    area: str | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AuditListOut:
    _owner(actor)
    try:
        return settings_admin.list_audit(session, area, cursor, limit)
    except settings_admin.SettingsAdminError as exc:
        raise _domain(exc) from exc
