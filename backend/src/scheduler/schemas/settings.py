"""Settings, import/export and audit API DTOs (BE-19)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from scheduler.schemas.plan import ChangeOut, PlanSummaryOut


class SettingsOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    meta: dict[str, dict[str, Any]]
    json_schema: dict[str, dict[str, Any]]


class SettingsPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: dict[str, Any]
    version: int = Field(ge=1)


class SettingsResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: bool


class SettingsSectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section: str
    data: dict[str, Any]
    version: int
    updated_at: datetime
    updated_by: str


class SettingsExportOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int
    exported_at: datetime
    settings: dict[str, dict[str, Any]]
    vocab: list[dict[str, Any]]
    calendars_routing_by_name: dict[str, str]


class SettingsImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: dict[str, Any]
    dry_run: bool = True


class SettingsImportOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dry_run: bool
    sections: dict[str, dict[str, Any]]
    vocab: dict[str, int]


class PrecedencePreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order: list[str]


class PrecedencePreviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warnings: list[str]
    changes_this_week: PlanSummaryOut
    sample_changes: list[ChangeOut]


class AuditItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    ts: datetime
    actor: str
    area: str
    action: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class AuditListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AuditItemOut]
    next_cursor: str | None
