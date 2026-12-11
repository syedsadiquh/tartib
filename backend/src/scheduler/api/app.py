"""FastAPI application factory (04-backend-api).

Startup seeds the defaults that are missing (DB-02); routers arrive with BE-01, which
also puts the Alembic head check in front of the seeding.

Every route is mounted under ``API_PREFIX`` (D-46). ``/api/docs`` and ``/api/openapi.json``
stay outside it because tooling pins them.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from scheduler import __version__
from scheduler.constants import API_PREFIX
from scheduler.seed.seeder import seed_on_startup

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Seed before serving: a start on an empty database must be usable."""
    seed_on_startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Tartib API",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    @app.get(f"{API_PREFIX}/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
