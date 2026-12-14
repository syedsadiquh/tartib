"""FastAPI application factory, startup checks and generated API reference."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as distribution_version
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel, Field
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
from scheduler.api.middleware import IdempotencyMiddleware, RequestContextMiddleware
from scheduler.api.routers.agent import router as agent_router
from scheduler.api.routers.auth import router as auth_router
from scheduler.api.routers.calendars import router as calendars_router
from scheduler.api.routers.capture import router as capture_router
from scheduler.api.routers.decisions import router as decisions_router
from scheduler.api.routers.google import router as google_router
from scheduler.api.routers.habits import router as habits_router
from scheduler.api.routers.logs import router as logs_router
from scheduler.api.routers.onboarding import router as onboarding_router
from scheduler.api.routers.placements import router as placements_router
from scheduler.api.routers.plan import router as plan_router
from scheduler.api.routers.prayers import router as prayers_router
from scheduler.api.routers.read_models import router as read_models_router
from scheduler.api.routers.secrets import router as secrets_router
from scheduler.api.routers.settings import router as settings_router
from scheduler.api.routers.sync import router as sync_router
from scheduler.api.routers.tasks import router as tasks_router
from scheduler.api.routers.test_support import router as test_support_router
from scheduler.api.routers.undo import router as undo_router
from scheduler.api.routers.version import router as version_router
from scheduler.api.routers.vocab import router as vocab_router
from scheduler.config import get_env
from scheduler.constants import API_PREFIX
from scheduler.db import engine
from scheduler.seed.seeder import seed_on_startup

logger = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parents[3]


def _app_version() -> str:
    """The installed distribution's version, which release-please keeps in step.

    Read from package metadata rather than from `scheduler.__version__`: the
    literal in `__init__.py` is not what release-please bumps, so the two drift
    and `/health` would report a version nobody deployed (F-07).
    """
    try:
        return distribution_version("scheduler")
    except PackageNotFoundError:  # a source tree that was never installed
        return __version__


class HealthResponse(BaseModel):
    """Liveness response used by deployment probes, plus what is running."""

    status: Literal["ok"]
    #: The backend's own version; the web compares its major.minor against this.
    app_version: str = Field(default_factory=_app_version)
    #: The commit the image was built from (build arg `GIT_SHA`).
    git_sha: str = Field(default_factory=lambda: get_env().GIT_SHA)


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
            "is available at `/api/docs`, and the machine-readable schema at `/api/openapi.json`. "
            "Mutations accept an optional `Idempotency-Key`; keys replay the stored JSON response "
            "for the same method and path for 48 hours."
        ),
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        openapi_tags=[
            {"name": "meta", "description": "Service health and API metadata."},
            {
                "name": "undo",
                "description": "Reverse recent mutations with server-stored inverse actions.",
            },
            {
                "name": "secrets",
                "description": "Manage encrypted integration credentials without returning values.",
            },
            {
                "name": "auth",
                "description": "Magic-link sign-in, the current owner and active sessions.",
            },
            {
                "name": "tasks",
                "description": "Capture, read and filter tasks with their capture gates.",
            },
            {
                "name": "habits",
                "description": "Habits, their windows, streak counters and archival.",
            },
            {
                "name": "prayers",
                "description": "Daily prayer anchors, validity windows, qada and completion.",
            },
            {"name": "plan", "description": "Dry-run schedule proposals and their review history."},
            {"name": "vocab", "description": "Owner-managed field vocabularies."},
            {
                "name": "google",
                "description": "The Google account connection, its token health and disconnection.",
            },
            {
                "name": "calendars",
                "description": "Discovered calendars, their routing flags and the routing table.",
            },
            {
                "name": "sync",
                "description": "Inbound Google Calendar sync: meetings, user moves and orphans.",
            },
        ],
        lifespan=lifespan,
    )
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(agent_router)
    app.include_router(auth_router)
    app.include_router(decisions_router)
    app.include_router(google_router)
    app.include_router(calendars_router)
    app.include_router(capture_router)
    app.include_router(sync_router)
    app.include_router(tasks_router)
    app.include_router(habits_router)
    app.include_router(logs_router)
    app.include_router(onboarding_router)
    app.include_router(prayers_router)
    app.include_router(read_models_router)
    app.include_router(plan_router)
    app.include_router(placements_router)
    app.include_router(undo_router)
    app.include_router(secrets_router)
    app.include_router(settings_router)
    app.include_router(vocab_router)
    app.include_router(version_router)
    if get_env().APP_ENV == "test":
        app.include_router(test_support_router)

    @app.get(
        f"{API_PREFIX}/health",
        tags=["meta"],
        summary="Check API health",
        description=(
            "Returns `ok` when the API process is ready to serve requests, with the version and "
            "the commit it was built from. The web app compares its own major.minor against "
            "`app_version` and warns when a deploy is half-rolled-out (F-07)."
        ),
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
            for method, operation in path_item.items():
                if not isinstance(operation, dict) or "responses" not in operation:
                    continue
                if method.lower() in {"post", "patch", "delete"}:
                    parameters = operation.setdefault("parameters", [])
                    if not any(
                        parameter.get("name") == "Idempotency-Key"
                        and parameter.get("in") == "header"
                        for parameter in parameters
                        if isinstance(parameter, dict)
                    ):
                        parameters.append(
                            {
                                "name": "Idempotency-Key",
                                "in": "header",
                                "required": False,
                                "description": (
                                    "Optional client key for a JSON response replay "
                                    "within 48 hours."
                                ),
                                "schema": {"type": "string"},
                            }
                        )
                responses = operation["responses"]
                if method.lower() in {"post", "patch", "delete"}:
                    responses.setdefault(
                        "409",
                        _error_response("The request conflicts with current state or key use."),
                    )
                if "422" in responses:
                    content = (responses["422"] or {}).get("content") or {}
                    schema_ref = ((content.get("application/json") or {}).get("schema") or {}).get(
                        "$ref", ""
                    )
                    if schema_ref.endswith("HTTPValidationError"):
                        # FastAPI's automatic body-validation response; the API answers 400.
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
