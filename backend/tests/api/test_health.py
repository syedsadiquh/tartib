"""F-02 smoke test: the app factory exposes the health route.

Real router tests arrive with BE-01.
"""

from __future__ import annotations

from importlib.metadata import version

from fastapi.testclient import TestClient

from scheduler.api.app import create_app
from scheduler.config import get_env
from scheduler.constants import API_PREFIX


def test_health_returns_ok() -> None:
    client = TestClient(create_app())
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    # F-07 extended the body with the deployed version and commit.
    assert response.json() == {
        "status": "ok",
        "app_version": version("scheduler"),
        "git_sha": get_env().GIT_SHA,
    }


def test_openapi_is_served_under_api() -> None:
    client = TestClient(create_app())

    assert client.get("/api/openapi.json").status_code == 200
    assert client.get("/api/docs").status_code == 200


def test_routes_are_versioned_and_tools_are_not() -> None:
    """D-46: everything under /api/v1, the two tooling paths pinned outside it."""
    paths = create_app().openapi()["paths"]

    assert f"{API_PREFIX}/health" in paths
    assert "/api/health" not in paths
    # The bare /api root must never answer: a client that forgets the version gets a 404,
    # not a silent alias that would survive a v2 bump.
    assert TestClient(create_app()).get("/api/health").status_code == 404
