"""BE-27 live version contract polled by the web client (D-29)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class VersionOut(BaseModel):
    """Everything the open app needs to decide whether to refetch."""

    model_config = ConfigDict(extra="forbid")

    data_version: int
    plan_run_id: UUID | None
    ask_count: int
    safe_applied_last_min: int
    last_plan_at: datetime | None
    worker_ok: bool
