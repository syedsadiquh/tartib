"""Request and response bodies for the Google account endpoints (IN-02, SET-1)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GoogleConnectOut(BaseModel):
    """The consent URL the browser navigates to."""

    auth_url: str = Field(description="Google consent URL carrying the PKCE state.")


class GoogleStatusOut(BaseModel):
    """SET-1 token health: who is connected, with which scopes, and whether it still works."""

    connected: bool
    email: str | None = None
    scopes: list[str] = Field(default_factory=list)
    status: str | None = Field(
        default=None,
        description="`connected`, `expired`, `revoked` or `error`; `null` when never connected.",
    )
    token_expires_at: datetime | None = None
    last_ok_at: datetime | None = None
    last_error: str | None = None
    redirect_uri: str


class GoogleDisconnectIn(BaseModel):
    """Disconnecting drops the stored tokens, so it needs an explicit confirmation."""

    confirm: bool = Field(default=False, description="Must be `true`; the UI asks first.")
