"""Owner settings writes, backup/import, previews and audit reads (BE-19)."""

from __future__ import annotations

import base64
import binascii
from dataclasses import replace
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine import diff, plan, what_if
from scheduler.models import OWNER_ID, AppSetting, AuditEntry, Calendar, VocabItem
from scheduler.schemas.plan import ChangeOut, PlanSummaryOut
from scheduler.schemas.settings import (
    AuditItemOut,
    AuditListOut,
    PrecedencePreviewOut,
    SettingsExportOut,
    SettingsImportIn,
    SettingsImportOut,
    SettingsOut,
    SettingsPatchIn,
    SettingsResetIn,
    SettingsSectionOut,
)
from scheduler.services import audit, jobs, snapshot
from scheduler.services.actor import ActorContext
from scheduler.services.settings import clear_settings_cache, get_settings
from scheduler.services.settings_models import SECTION_MODELS, PrecedenceSettings, SettingsSection


class SettingsAdminError(ValueError):
    """An expected settings-admin request failure."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def _section(name: str) -> type[SettingsSection]:
    model = SECTION_MODELS.get(name)
    if model is None:
        raise SettingsAdminError(
            "UNKNOWN_SETTINGS_SECTION", f"Unknown settings section '{name}'.", 404
        )
    return model


def _deep_merge(current: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    merged = dict(current)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _validated(section: str, data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SettingsAdminError(
            "INVALID_SETTINGS", f"Settings section '{section}' must be an object."
        )
    try:
        model = _section(section)
        validated: SettingsSection = model.model_validate(data)
        return validated.model_dump(mode="json")
    except ValidationError as exc:
        raise SettingsAdminError(
            "INVALID_SETTINGS",
            f"Settings section '{section}' is invalid.",
            422,
            {"errors": exc.errors()},
        ) from exc


def _changed(
    actor: ActorContext,
    session: Session,
    section: str,
    before: dict[str, Any],
    after: dict[str, Any],
) -> None:
    audit.record(
        actor,
        session,
        "settings",
        f"{section}.updated",
        before,
        after,
    )
    clear_settings_cache(session)
    settings = get_settings(session)
    jobs.enqueue_replan(session, "settings", settings.block_rules.replan_debounce_sec)


def get_all(session: Session) -> SettingsOut:
    rows = session.scalars(
        select(AppSetting).where(AppSetting.user_id == OWNER_ID).order_by(AppSetting.section)
    ).all()
    data = {row.section: row.data for row in rows}
    meta = {
        row.section: {
            "version": row.version,
            "updated_at": row.updated_at,
            "updated_by": row.updated_by,
        }
        for row in rows
    }
    schemas = {name: model.model_json_schema() for name, model in SECTION_MODELS.items()}
    return SettingsOut(**data, meta=meta, json_schema=schemas)


def patch(
    actor: ActorContext,
    session: Session,
    section: str,
    payload: SettingsPatchIn,
) -> SettingsSectionOut:
    _section(section)
    if not payload.data:
        raise SettingsAdminError("EMPTY_SETTINGS_PATCH", "At least one setting field is required.")
    row = session.scalar(
        select(AppSetting)
        .where(AppSetting.user_id == OWNER_ID, AppSetting.section == section)
        .with_for_update()
    )
    if row is None:
        raise SettingsAdminError(
            "UNKNOWN_SETTINGS_SECTION", f"Unknown settings section '{section}'.", 404
        )
    if row.version != payload.version:
        raise SettingsAdminError(
            "SETTINGS_VERSION_CONFLICT",
            "Settings changed since this form was loaded.",
            409,
            {"expected_version": payload.version, "current_version": row.version},
        )
    before = dict(row.data)
    after = _validated(section, _deep_merge(before, payload.data))
    if after != before:
        row.data = after
        row.version += 1
        row.updated_by = actor.actor
        _changed(actor, session, section, before, after)
        session.flush()
        session.refresh(row)
    return SettingsSectionOut(
        section=section,
        data=row.data,
        version=row.version,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


def reset(
    actor: ActorContext,
    session: Session,
    section: str,
    payload: SettingsResetIn,
) -> SettingsSectionOut:
    model = _section(section)
    if not payload.confirm:
        raise SettingsAdminError(
            "CONFIRM_REQUIRED", "Confirm resetting this section to defaults.", 409
        )
    row = session.scalar(
        select(AppSetting)
        .where(AppSetting.user_id == OWNER_ID, AppSetting.section == section)
        .with_for_update()
    )
    if row is None:
        raise SettingsAdminError(
            "UNKNOWN_SETTINGS_SECTION", f"Unknown settings section '{section}'.", 404
        )
    before = dict(row.data)
    after = model().model_dump(mode="json")
    if after != before:
        row.data = after
        row.version += 1
        row.updated_by = actor.actor
        _changed(actor, session, section, before, after)
        session.flush()
        session.refresh(row)
    return SettingsSectionOut(
        section=section,
        data=row.data,
        version=row.version,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


def _routing_names(session: Session, calendar_data: dict[str, Any]) -> dict[str, str]:
    route_fields = (
        "prayers_calendar_id",
        "qada_calendar_id",
        "habits_calendar_id",
        "fallback_task_calendar_id",
    )
    ids = {
        UUID(str(calendar_data[key])) for key in route_fields if calendar_data.get(key) is not None
    }
    rows = (
        session.scalars(
            select(Calendar).where(Calendar.user_id == OWNER_ID, Calendar.id.in_(ids))
        ).all()
        if ids
        else []
    )
    names_by_id = {row.id: row.summary for row in rows}
    return {
        key.removesuffix("_calendar_id"): names_by_id[UUID(str(calendar_data[key]))]
        for key in route_fields
        if calendar_data.get(key) is not None and UUID(str(calendar_data[key])) in names_by_id
    }


def export(session: Session) -> SettingsExportOut:
    rows = session.scalars(
        select(AppSetting).where(AppSetting.user_id == OWNER_ID).order_by(AppSetting.section)
    ).all()
    settings_data = {row.section: dict(row.data) for row in rows}
    route_names = _routing_names(session, settings_data.get("calendars", {}))
    calendars = settings_data.get("calendars", {})
    for key in (
        "prayers_calendar_id",
        "qada_calendar_id",
        "habits_calendar_id",
        "fallback_task_calendar_id",
    ):
        calendars[key] = None
    vocab_rows = session.scalars(
        select(VocabItem)
        .where(VocabItem.user_id == OWNER_ID)
        .order_by(VocabItem.kind, VocabItem.sort, VocabItem.key)
    ).all()
    vocab = [
        {
            "kind": row.kind,
            "key": row.key,
            "label": row.label,
            "sort": row.sort,
            "enabled": row.enabled,
            "meta": row.meta,
        }
        for row in vocab_rows
    ]
    return SettingsExportOut(
        version=1,
        exported_at=now(),
        settings=settings_data,
        vocab=vocab,
        calendars_routing_by_name=route_names,
    )


def _import_document(
    session: Session, document: dict[str, Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, str], list[dict[str, Any]]]:
    if document.get("version") != 1 or not isinstance(document.get("settings"), dict):
        raise SettingsAdminError("INVALID_IMPORT", "The settings export format is invalid.")
    imported = document["settings"]
    unknown = sorted(set(imported) - set(SECTION_MODELS))
    if unknown:
        raise SettingsAdminError(
            "INVALID_IMPORT",
            "The export contains unknown settings sections.",
            422,
            {"sections": unknown},
        )
    validated = {name: _validated(name, data) for name, data in imported.items()}
    current_rows = session.scalars(select(AppSetting).where(AppSetting.user_id == OWNER_ID)).all()
    current = {row.section: row.data for row in current_rows}
    route_names = document.get("calendars_routing_by_name") or {}
    if not isinstance(route_names, dict):
        raise SettingsAdminError("INVALID_IMPORT", "Calendar routes must be an object.")
    unmatched_routes: dict[str, str] = {}
    calendar_rows = session.scalars(
        select(Calendar).where(Calendar.user_id == OWNER_ID, Calendar.enabled.is_(True))
    ).all()
    by_name: dict[str, list[Calendar]] = {}
    for row in calendar_rows:
        by_name.setdefault(row.summary, []).append(row)
    calendar_settings = dict(validated.get("calendars", current.get("calendars", {})))
    route_fields = {
        "prayers_calendar_id",
        "qada_calendar_id",
        "habits_calendar_id",
        "fallback_task_calendar_id",
    }
    represented_fields = {f"{route}_calendar_id" for route in route_names}
    for field in route_fields - represented_fields:
        if calendar_settings.get(field) is None:
            calendar_settings[field] = current.get("calendars", {}).get(field)
    for route, name in route_names.items():
        if not isinstance(route, str) or not isinstance(name, str):
            raise SettingsAdminError("INVALID_IMPORT", "Calendar route names must be strings.")
        field = f"{route}_calendar_id"
        matches = by_name.get(name, [])
        if field not in route_fields:
            raise SettingsAdminError(
                "INVALID_IMPORT", "The export contains an unknown calendar route."
            )
        if len(matches) == 1:
            calendar_settings[field] = str(matches[0].id)
        else:
            unmatched_routes[field] = str(name)
            calendar_settings[field] = current.get("calendars", {}).get(field)
    if "calendars" in validated:
        validated["calendars"] = _validated("calendars", calendar_settings)
    vocab = document.get("vocab", [])
    if not isinstance(vocab, list):
        raise SettingsAdminError("INVALID_IMPORT", "The vocabulary export must be a list.")
    vocab_keys: set[tuple[str, str]] = set()
    for row in vocab:
        if (
            not isinstance(row, dict)
            or not {"kind", "key", "label", "sort", "enabled", "meta"} <= set(row)
            or row.get("kind") not in {"subject", "priority", "effort", "split_mode"}
            or not isinstance(row.get("key"), str)
            or not isinstance(row.get("label"), str)
            or type(row.get("sort")) is not int
            or not isinstance(row.get("enabled"), bool)
            or not isinstance(row.get("meta"), dict)
        ):
            raise SettingsAdminError("INVALID_IMPORT", "A vocabulary entry is malformed.")
        unique_key = (str(row["kind"]), str(row["key"]))
        if unique_key in vocab_keys:
            raise SettingsAdminError("INVALID_IMPORT", "Vocabulary keys must not repeat.")
        vocab_keys.add(unique_key)
        if row["kind"] == "split_mode" and row["meta"].get("behaviour") not in {
            "atomic",
            "subtasks",
            "auto",
        }:
            raise SettingsAdminError("INVALID_IMPORT", "Split modes require a valid behaviour.")
    return validated, unmatched_routes, vocab


def import_settings(
    actor: ActorContext, session: Session, payload: SettingsImportIn
) -> SettingsImportOut:
    incoming, unmatched_routes, vocab = _import_document(session, payload.document)
    rows = session.scalars(select(AppSetting).where(AppSetting.user_id == OWNER_ID)).all()
    row_by_section = {row.section: row for row in rows}
    section_diffs: dict[str, dict[str, Any]] = {}
    for section, after in incoming.items():
        before = dict(row_by_section[section].data)
        section_diffs[section] = {"changed": before != after, "before": before, "after": after}
    if unmatched_routes:
        section_diffs.setdefault("calendars", {"changed": False, "before": {}, "after": {}})[
            "unmatched_routes"
        ] = unmatched_routes

    existing_vocab_rows = session.scalars(
        select(VocabItem).where(VocabItem.user_id == OWNER_ID)
    ).all()
    existing_vocab = {(row.kind, row.key): row for row in existing_vocab_rows}
    vocab_counts = {"added": 0, "updated": 0, "unchanged": 0}
    vocab_changes: list[tuple[dict[str, Any], VocabItem | None, bool, dict[str, Any] | None]] = []
    for raw in vocab:
        values = {key: raw[key] for key in ("kind", "key", "label", "sort", "enabled", "meta")}
        key = (str(values["kind"]), str(values["key"]))
        row = existing_vocab.get(key)
        changed = row is None or any(
            getattr(row, field) != values[field] for field in values if field not in {"kind", "key"}
        )
        vocab_counts["added" if row is None else "updated" if changed else "unchanged"] += 1
        before_vocab = (
            {
                "kind": row.kind,
                "key": row.key,
                "label": row.label,
                "sort": row.sort,
                "enabled": row.enabled,
                "meta": row.meta,
            }
            if row is not None
            else None
        )
        vocab_changes.append((values, row, changed, before_vocab))

    if not payload.dry_run:
        for section, diff_item in section_diffs.items():
            if section not in incoming or not diff_item["changed"]:
                continue
            setting_row = row_by_section[section]
            session.refresh(setting_row, with_for_update=True)
            setting_row.data = diff_item["after"]
            setting_row.version += 1
            setting_row.updated_by = actor.actor
            audit.record(
                actor,
                session,
                "settings",
                f"{section}.imported",
                diff_item["before"],
                diff_item["after"],
            )
        for values, row, changed, before_vocab in vocab_changes:
            if not changed:
                continue
            if row is None:
                row = VocabItem(user_id=OWNER_ID, **values)
                session.add(row)
            else:
                for field in ("label", "sort", "enabled", "meta"):
                    setattr(row, field, values[field])
            audit.record(
                actor,
                session,
                "vocab",
                "imported",
                before_vocab,
                {key: value for key, value in values.items()},
            )
        if (
            any(item["changed"] for item in section_diffs.values())
            or vocab_counts["added"]
            or vocab_counts["updated"]
        ):
            clear_settings_cache(session)
            settings = get_settings(session)
            jobs.enqueue_replan(session, "settings", settings.block_rules.replan_debounce_sec)
    return SettingsImportOut(dry_run=payload.dry_run, sections=section_diffs, vocab=vocab_counts)


def preview_precedence(session: Session, order: list[str]) -> PrecedencePreviewOut:
    try:
        validated = PrecedenceSettings.model_validate({"order": order})
    except ValidationError as exc:
        raise SettingsAdminError(
            "INVALID_PRECEDENCE", "The precedence order is invalid.", 422, {"errors": exc.errors()}
        ) from exc
    base, current = snapshot.build(session, now())
    before = plan(base)
    changed_base = replace(base, settings=replace(base.settings, precedence=tuple(validated.order)))
    analysis = what_if(base, before, lambda _base: changed_base)
    after = plan(changed_base)
    changes = diff(current, after, changed_base)
    summary = PlanSummaryOut(
        create=sum(item.kind == "create" for item in changes),
        move=sum(item.kind == "move" for item in changes),
        resize=sum(item.kind == "resize" for item in changes),
        delete=sum(item.kind == "delete" for item in changes),
        safe=sum(item.classification == "safe" for item in changes),
        ask=sum(item.classification == "ask" for item in changes),
        flags=len(after.flags),
    )
    warnings: list[str] = []
    above = validated.order[: validated.order.index("prayers")]
    for key in above:
        if key == "meetings":
            continue
        label = key.replace("_", " ").title()
        subject = {
            "habits": "a habit",
            "tasks": "a task",
            "pinned": "a pinned block",
            "office_hours": "office hours",
        }.get(key, label.lower())
        warnings.append(
            f"Moving Prayers below {label} would let {subject} hold a prayer's slot "
            "and force a Qada."
        )
    samples: list[ChangeOut] = []
    for change in changes[:10]:
        samples.append(
            ChangeOut.model_validate(
                {
                    "id": change.id,
                    "kind": change.kind,
                    "group_key": change.group_key,
                    "ref_type": change.ref_type,
                    "ref_id": change.ref_id,
                    "placement_id": change.placement_id,
                    "block_kind": change.block_kind,
                    "title": change.title,
                    "from_interval": {
                        "start": change.from_interval.start,
                        "end": change.from_interval.end,
                    }
                    if change.from_interval
                    else None,
                    "to_interval": {
                        "start": change.to_interval.start,
                        "end": change.to_interval.end,
                    }
                    if change.to_interval
                    else None,
                    "cross_day": change.cross_day,
                    "delta_min": change.delta_min,
                    "rule": change.rule.value,
                    "reason": change.reason,
                    "why": list(change.why),
                    "classification": change.classification,
                    "requires": list(change.requires),
                    "meta": dict(change.meta),
                }
            )
        )
    del analysis
    return PrecedencePreviewOut(
        warnings=warnings, changes_this_week=summary, sample_changes=samples
    )


def _encode_audit_cursor(row_id: int) -> str:
    return base64.urlsafe_b64encode(str(row_id).encode()).decode().rstrip("=")


def _decode_audit_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        value = int(raw)
        if value < 1:
            raise ValueError("cursor ID must be positive")
        return value
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise SettingsAdminError("INVALID_CURSOR", "The audit cursor is invalid.", 400) from exc


def list_audit(
    session: Session, area: str | None, cursor: str | None, limit: int = 50
) -> AuditListOut:
    clauses = [AuditEntry.user_id == OWNER_ID]
    if area:
        clauses.append(AuditEntry.area == area)
    if cursor:
        clauses.append(AuditEntry.id < _decode_audit_cursor(cursor))
    rows = session.scalars(
        select(AuditEntry).where(*clauses).order_by(AuditEntry.id.desc()).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = rows[:limit]
    return AuditListOut(
        items=[
            AuditItemOut(
                id=row.id,
                ts=row.ts,
                actor=row.actor,
                area=row.area,
                action=row.action,
                before=row.before,
                after=row.after,
            )
            for row in page
        ],
        next_cursor=_encode_audit_cursor(page[-1].id) if has_more and page else None,
    )
