"""Secret API request and redacted response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator


class SecretSetIn(BaseModel):
    """Write-only secret value accepted by the settings API."""

    model_config = ConfigDict(extra="forbid")

    value: SecretStr

    @field_validator("value")
    @classmethod
    def _must_not_be_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("value must not be blank")
        return value


class SecretStatusOut(BaseModel):
    """Metadata only; secret values are never included in API responses."""

    model_config = ConfigDict(extra="forbid")

    name: str
    is_set: bool
    source: Literal["db", "env", "none"]
