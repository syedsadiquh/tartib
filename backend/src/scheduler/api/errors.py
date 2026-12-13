"""HTTP exception types and the stable JSON error envelope."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class ErrorBody(BaseModel):
    """One machine-readable API error."""

    code: str
    message: str
    details: dict[str, Any] | list[dict[str, Any]] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    """The error JSON envelope used by every API error response."""

    error: ErrorBody

    @classmethod
    def internal_error(cls) -> ErrorEnvelope:
        """Build a message-safe response for unexpected server failures."""
        return cls(error=ErrorBody(code="INTERNAL_ERROR", message="An unexpected error occurred."))


class DomainError(Exception):
    """Base exception for expected domain failures returned to the API caller."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int,
        details: dict[str, Any] | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}
        #: Extra response headers, e.g. a 429's ``Retry-After`` (AGT-10).
        self.headers = headers or {}


class NotFound(DomainError):
    """A requested domain entity does not exist."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code, message, 404, details)


class Conflict(DomainError):
    """A request conflicts with the current state."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code, message, 409, details)


class Unprocessable(DomainError):
    """A request is structurally valid but violates a domain rule."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code, message, 422, details)


class Forbidden(DomainError):
    """The current actor is not allowed to perform the action."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code, message, 403, details)


async def domain_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Render domain exceptions with the status and stable shape they declare."""
    assert isinstance(exc, DomainError)
    envelope = ErrorEnvelope(
        error=ErrorBody(code=exc.code, message=exc.message, details=exc.details)
    )
    return JSONResponse(
        status_code=exc.status,
        content=envelope.model_dump(mode="json"),
        headers=exc.headers or None,
    )


async def validation_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Render Pydantic/FastAPI validation details as HTTP 400."""
    assert isinstance(exc, RequestValidationError)
    envelope = ErrorEnvelope(
        error=ErrorBody(
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=jsonable_encoder(exc.errors()),
        )
    )
    return JSONResponse(status_code=400, content=envelope.model_dump(mode="json"))


async def http_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Normalize framework HTTP errors such as an unknown route."""
    assert isinstance(exc, StarletteHTTPException)
    message = exc.detail if isinstance(exc.detail, str) else "The request could not be completed."
    code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
    envelope = ErrorEnvelope(error=ErrorBody(code=code, message=message))
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope.model_dump(mode="json"),
        headers=exc.headers,
    )


async def internal_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return a safe 500 envelope without putting exception text into logs or responses."""
    request_id = getattr(request.state, "request_id", None)
    logger.error("unhandled request exception (%s)", type(exc).__name__)
    headers = {"X-Request-Id": request_id} if request_id else None
    return JSONResponse(
        status_code=500,
        content=ErrorEnvelope.internal_error().model_dump(mode="json"),
        headers=headers,
    )
