"""Authentication request and response shapes (BE-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MagicLinkIn(BaseModel):
    """Address that should receive the sign-in link; matched against the owner."""

    model_config = ConfigDict(extra="forbid")

    email: str

    @field_validator("email")
    @classmethod
    def _looks_like_an_address(cls, value: str) -> str:
        cleaned = value.strip()
        local, _, domain = cleaned.partition("@")
        if not local or "." not in domain:
            raise ValueError("email must be a single valid address")
        return cleaned


class AcceptedOut(BaseModel):
    """Deliberately uniform answer: it never reveals whether the address matched."""

    status: Literal["accepted"] = "accepted"


class MeOut(BaseModel):
    """The signed-in owner and the two facts the shell needs on load."""

    email: str
    display_name: str
    has_passkey: bool
    google_connected: bool


class SessionOut(BaseModel):
    """One active browser session; the token itself is never exposed."""

    id: UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    ip: str | None
    current: bool


class LogoutOut(BaseModel):
    """Confirmation that the current session was revoked and its cookie cleared."""

    logged_out: bool


class PasskeyRegisterIn(BaseModel):
    """Browser attestation plus the label the owner sees in Settings."""

    model_config = ConfigDict(extra="forbid")

    credential: dict[str, Any]
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _trim(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class PasskeyLoginIn(BaseModel):
    """Browser assertion produced from the login options."""

    model_config = ConfigDict(extra="forbid")

    credential: dict[str, Any]


class PasskeyOut(BaseModel):
    """One registered passkey; key material is never exposed."""

    id: UUID
    name: str
    created_at: datetime
    last_used_at: datetime | None


class DisplayNameIn(BaseModel):
    """The only profile field the owner can change."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def _trim(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name must not be blank")
        return cleaned
