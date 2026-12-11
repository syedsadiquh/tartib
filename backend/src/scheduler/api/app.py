"""FastAPI application factory, startup checks and generated API reference."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel
from sqlalchemy.engine import Connection
from starlette.exceptions import HTTPException as StarletteHTTPException

from scheduler import __version__
from scheduler.api.errors import (
    DomainError,
    ErrorEnvelope,
    domain_error_handler,
    http_error_handler,
    internal_error_handler,
    validation_error_handler,
)
from scheduler.api.middleware import RequestContextMiddleware
from scheduler.constants import API_PREFIX
from scheduler.db import engine
from scheduler.seed.seeder import seed_on_startup

logger = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parents[3]


class HealthResponse(BaseModel):
    """Liveness response used by deployment probes."""

    status: Literal["ok"]


def verify_migration_heads(connection: Connection, script_heads: set[str]) -> None:
    """Refuse service when the database does not match the checked-in migration heads."""
    database_heads = set(MigrationContext.configure(connection).get_current_heads())
    if database_heads != script_heads:
        actual = ", ".join(sorted(database_heads)) or "none"
        expected = ", ".join(sorted(script_heads)) or "none"
        raise RuntimeError(
            f"Database migration heads ({actual}) do not match code ({expected}); "
            "run `alembic upgrade head` before starting the API."
        )


def check_database_migrations() -> None:
    """Compare Alembic's current database revision with the code's head revision."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    script_heads = set(ScriptDirectory.from_config(config).get_heads())
    with engine.connect() as connection:
        verify_migration_heads(connection, script_heads)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Check schema compatibility before seeding and serving requests."""
    check_database_migrations()
    seed_on_startup()
    yield


def _error_response(description: str) -> dict[str, object]:
    return {
        "description": description,
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
    }


def create_app() -> FastAPI:
    """Build the versioned HTTP application and its Swagger/OpenAPI documentation."""
    app = FastAPI(
        title="Tartib API",
        summary="Prayer-first personal scheduling API",
        description=(
            "HTTP API for Tartib, a single-user prayer-first scheduler. Routes live under "
            f"`{API_PREFIX}`. Timestamps use ISO 8601 with an explicit UTC offset, dates use "
            "`YYYY-MM-DD`, and JSON field names use `snake_case`. Every response carries an "
            '`X-Request-Id` header. Errors use `{"error": {"code", "message", '
            '"details"}}`; request validation returns HTTP 400. The interactive reference '
            "is available at `/api/docs`, and the machine-readable schema at `/api/openapi.json`."
        ),
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        openapi_tags=[
            {"name": "meta", "description": "Service health and API metadata."},
        ],
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)

    @app.get(
        f"{API_PREFIX}/health",
        tags=["meta"],
        summary="Check API health",
        description="Returns `ok` when the API process is ready to serve requests.",
        response_model=HealthResponse,
        responses={
            400: {"model": ErrorEnvelope, "description": "Request validation failed."},
            404: {"model": ErrorEnvelope, "description": "The requested route was not found."},
            500: {"model": ErrorEnvelope, "description": "An unexpected server error occurred."},
        },
    )
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    app.add_exception_handler(DomainError, domain_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, internal_error_handler)

    def custom_openapi() -> dict[str, object]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            summary=app.summary,
            description=app.description,
            routes=app.routes,
            tags=app.openapi_tags,
        )
        for path_item in schema["paths"].values():
            for operation in path_item.values():
                if not isinstance(operation, dict) or "responses" not in operation:
                    continue
                responses = operation["responses"]
                if "422" in responses:
                    del responses["422"]
                    responses["400"] = _error_response("Request validation failed.")
                for response in responses.values():
                    if not isinstance(response, dict):
                        continue
                    response.setdefault("headers", {})["X-Request-Id"] = {
                        "description": (
                            "Request identifier echoed from the request or generated by the API."
                        ),
                        "schema": {"type": "string"},
                    }
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
    return app


app = create_app()
