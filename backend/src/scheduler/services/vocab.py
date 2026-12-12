"""Owner CRUD for user-maintained field vocabularies (SET-17)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, AppSetting, Habit, Task, VocabItem
from scheduler.schemas.vocab import VocabCreateIn, VocabKind, VocabPatchIn, VocabReorderIn
from scheduler.services import audit, jobs
from scheduler.services.actor import ActorContext
from scheduler.services.settings import clear_settings_cache, get_settings

KINDS = {"subject", "priority", "effort", "split_mode"}
_SETTING_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "subject": (("task_defaults", "subject_key"),),
    "priority": (("task_defaults", "priority_key"), ("habit_defaults", "priority_key")),
    "effort": (("task_defaults", "effort_key"),),
    "split_mode": (("task_defaults", "split_key"),),
}


class VocabularyError(ValueError):
    """Expected vocabulary request failure with a stable API error contract."""

    def __init__(
        self, code: str, message: str, status: int = 422, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def _kind(kind: str) -> VocabKind:
    if kind not in KINDS:
        raise VocabularyError("UNKNOWN_VOCAB_KIND", f"Unsupported vocabulary kind '{kind}'.", 404)
    return kind  # type: ignore[return-value]


def _row(session: Session, kind: str, item_id: UUID, *, lock: bool = False) -> VocabItem:
    query = select(VocabItem).where(
        VocabItem.user_id == OWNER_ID, VocabItem.kind == kind, VocabItem.id == item_id
    )
    if lock:
        query = query.with_for_update()
    row = session.scalar(query)
    if row is None:
        raise VocabularyError("VOCAB_NOT_FOUND", "Vocabulary item was not found.", 404)
    return row


def list_items(session: Session, kind: str) -> list[VocabItem]:
    kind = _kind(kind)
    return list(
        session.scalars(
            select(VocabItem)
            .where(VocabItem.user_id == OWNER_ID, VocabItem.kind == kind)
            .order_by(VocabItem.sort, VocabItem.key, VocabItem.id)
        ).all()
    )


def _changed(actor: ActorContext, session: Session, kind: str) -> None:
    clear_settings_cache(session)
    settings = get_settings(session)
    jobs.enqueue_replan(session, "vocab", settings.block_rules.replan_debounce_sec)


def _item_snapshot(row: VocabItem) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "key": row.key,
        "label": row.label,
        "sort": row.sort,
        "enabled": row.enabled,
        "meta": row.meta,
    }


def _audit_item(
    actor: ActorContext,
    session: Session,
    kind: str,
    action: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    audit.record(actor, session, f"vocab:{kind}", action, before, after)


def _buffer_setting(session: Session, actor: ActorContext, key: str, *, add: bool) -> None:
    row = session.scalar(
        select(AppSetting)
        .where(AppSetting.user_id == OWNER_ID, AppSetting.section == "block_rules")
        .with_for_update()
    )
    if row is None:
        raise VocabularyError("SETTINGS_UNAVAILABLE", "Block rule settings are unavailable.", 500)
    before = dict(row.data)
    buffers = dict(before.get("buffers_by_effort", {}))
    if add:
        if key in buffers:
            return
        buffers[key] = 0
    else:
        if key not in buffers:
            return
        buffers.pop(key)
    after = {**before, "buffers_by_effort": buffers}
    row.data = after
    row.version += 1
    row.updated_by = actor.actor
    audit.record(actor, session, "settings", "block_rules.updated", before, after)


def create(actor: ActorContext, session: Session, kind: str, payload: VocabCreateIn) -> VocabItem:
    kind = _kind(kind)
    key = payload.key.strip()
    label = payload.label.strip()
    if not key or not label:
        raise VocabularyError("INVALID_VOCAB", "Key and label must not be blank.")
    if session.scalar(
        select(VocabItem.id).where(
            VocabItem.user_id == OWNER_ID, VocabItem.kind == kind, VocabItem.key == key
        )
    ):
        raise VocabularyError("VOCAB_KEY_EXISTS", "That vocabulary key already exists.", 409)
    meta = dict(payload.meta)
    if kind == "split_mode" and meta.get("behaviour") not in {"atomic", "subtasks", "auto"}:
        raise VocabularyError(
            "INVALID_SPLIT_BEHAVIOUR",
            "split_mode meta.behaviour must be atomic, subtasks or auto.",
        )
    current = list_items(session, kind)
    row = VocabItem(
        user_id=OWNER_ID,
        kind=kind,
        key=key,
        label=label,
        sort=max((item.sort for item in current), default=0) + 1,
        enabled=True,
        meta=meta,
    )
    session.add(row)
    session.flush()
    if kind == "effort":
        _buffer_setting(session, actor, key, add=True)
    _audit_item(actor, session, kind, "created", None, _item_snapshot(row))
    _changed(actor, session, kind)
    return row


def patch(
    actor: ActorContext, session: Session, kind: str, item_id: UUID, payload: VocabPatchIn
) -> VocabItem:
    kind = _kind(kind)
    if payload.label is None and payload.meta is None:
        raise VocabularyError("EMPTY_VOCAB_PATCH", "At least one vocabulary field is required.")
    row = _row(session, kind, item_id, lock=True)
    before = _item_snapshot(row)
    if payload.label is not None:
        row.label = payload.label.strip()
        if not row.label:
            raise VocabularyError("INVALID_VOCAB", "Label must not be blank.")
    if payload.meta is not None:
        meta = dict(payload.meta)
        if kind == "split_mode" and meta.get("behaviour") not in {"atomic", "subtasks", "auto"}:
            raise VocabularyError(
                "INVALID_SPLIT_BEHAVIOUR",
                "split_mode meta.behaviour must be atomic, subtasks or auto.",
            )
        row.meta = meta
    after = _item_snapshot(row)
    if before != after:
        _audit_item(actor, session, kind, "updated", before, after)
        _changed(actor, session, kind)
    return row


def _reference_counts(session: Session, row: VocabItem) -> dict[str, int]:
    key = row.key
    task_field = {
        "subject": Task.subject_key,
        "priority": Task.priority_key,
        "effort": Task.effort_key,
        "split_mode": Task.split_key,
    }[row.kind]
    task_count = (
        session.scalar(
            select(func.count())
            .select_from(Task)
            .where(Task.user_id == OWNER_ID, task_field == key)
        )
        or 0
    )
    habit_count = 0
    if row.kind == "priority":
        habit_count = (
            session.scalar(
                select(func.count())
                .select_from(Habit)
                .where(Habit.user_id == OWNER_ID, Habit.priority_key == key)
            )
            or 0
        )
    setting_count = 0
    for section, field in _SETTING_FIELDS[row.kind]:
        setting = session.get(AppSetting, (OWNER_ID, section))
        if setting and setting.data.get(field) == key:
            setting_count += 1
    return {"tasks": int(task_count), "habits": int(habit_count), "settings": setting_count}


def delete(
    actor: ActorContext,
    session: Session,
    kind: str,
    item_id: UUID,
    *,
    disable: bool = False,
) -> dict[str, Any]:
    kind = _kind(kind)
    row = _row(session, kind, item_id, lock=True)
    before = _item_snapshot(row)
    counts = _reference_counts(session, row)
    if any(counts.values()):
        if not disable:
            raise VocabularyError(
                "VOCAB_IN_USE",
                "Vocabulary item is referenced and cannot be removed.",
                409,
                {"counts": counts},
            )
        if row.enabled:
            row.enabled = False
            _audit_item(actor, session, kind, "disabled", before, _item_snapshot(row))
            _changed(actor, session, kind)
        return {"id": row.id, "deleted": False, "enabled": row.enabled, "counts": counts}
    session.delete(row)
    session.flush()
    if kind == "effort":
        _buffer_setting(session, actor, row.key, add=False)
    _audit_item(actor, session, kind, "deleted", before, None)
    _changed(actor, session, kind)
    return {"id": item_id, "deleted": True, "enabled": False, "counts": counts}


def reorder(
    actor: ActorContext, session: Session, kind: str, payload: VocabReorderIn
) -> list[VocabItem]:
    kind = _kind(kind)
    rows = list_items(session, kind)
    by_id = {row.id: row for row in rows}
    if len(payload.ids) != len(set(payload.ids)) or set(payload.ids) != set(by_id):
        raise VocabularyError(
            "INVALID_VOCAB_ORDER",
            "Reorder must include each item of this kind exactly once.",
            400,
        )
    before = [_item_snapshot(row) for row in rows]
    for index, item_id in enumerate(payload.ids, start=1):
        by_id[item_id].sort = index
    after = [_item_snapshot(by_id[item_id]) for item_id in payload.ids]
    if before != after:
        _audit_item(actor, session, kind, "reordered", {"items": before}, {"items": after})
        _changed(actor, session, kind)
    return [by_id[item_id] for item_id in payload.ids]
