"""BE-01 application errors, startup checks, request IDs and OpenAPI documentation."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

import scheduler.api.app as api_module
from scheduler.api.app import HealthResponse, create_app, verify_migration_heads
from scheduler.api.errors import Conflict, NotFound, Unprocessable
from scheduler.constants import API_PREFIX


def test_unknown_route_uses_the_error_envelope_and_generated_request_id() -> None:
    response = TestClient(create_app()).get(f"{API_PREFIX}/missing")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "NOT_FOUND",
            "message": "Not Found",
            "details": {},
        }
    }
    assert response.headers["X-Request-Id"]


def test_existing_request_id_is_echoed() -> None:
    response = TestClient(create_app()).get(
        f"{API_PREFIX}/health", headers={"X-Request-Id": "trace-123"}
    )

    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "trace-123"


def test_domain_errors_keep_their_status_and_details() -> None:
    app = create_app()

    @app.get(f"{API_PREFIX}/test/not-found")
    def not_found() -> None:
        raise NotFound("TASK_NOT_FOUND", "Task was not found", {"task_id": "abc"})

    @app.get(f"{API_PREFIX}/test/conflict")
    def conflict() -> None:
        raise Conflict("CONFLICT_STATE", "Task cannot be changed")

    @app.get(f"{API_PREFIX}/test/unprocessable")
    def unprocessable() -> None:
        raise Unprocessable("UNPROCESSABLE_RULE", "Rule rejected the change")

    client = TestClient(app)
    assert client.get(f"{API_PREFIX}/test/not-found").status_code == 404
    assert client.get(f"{API_PREFIX}/test/not-found").json()["error"]["details"] == {
        "task_id": "abc"
    }
    assert client.get(f"{API_PREFIX}/test/conflict").status_code == 409
    assert client.get(f"{API_PREFIX}/test/unprocessable").status_code == 422


def test_validation_errors_are_400_and_have_openapi_error_schema() -> None:
    app = create_app()

    @app.get(f"{API_PREFIX}/test/validation", response_model=HealthResponse)
    def requires_integer(value: int) -> HealthResponse:
        return HealthResponse(status="ok")

    response = TestClient(app).get(f"{API_PREFIX}/test/validation", params={"value": "bad"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["details"][0]["loc"] == ["query", "value"]

    operation = app.openapi()["paths"][f"{API_PREFIX}/test/validation"]["get"]
    assert "400" in operation["responses"]
    assert "422" not in operation["responses"]
    assert "ErrorEnvelope" in str(operation["responses"]["400"])


def test_openapi_and_swagger_include_route_docs_and_request_id() -> None:
    app = create_app()
    client = TestClient(app)
    response = client.get("/api/openapi.json")
    schema = response.json()
    operation = schema["paths"][f"{API_PREFIX}/health"]["get"]

    assert response.status_code == 200
    assert client.get("/api/docs").status_code == 200
    assert client.get("/redoc").status_code == 404
    assert "single-user prayer-first scheduler" in schema["info"]["description"]
    assert operation["summary"] == "Check API health"
    assert "ready to serve" in operation["description"]
    assert "HealthResponse" in str(operation["responses"]["200"]["content"])
    assert "X-Request-Id" in operation["responses"]["200"]["headers"]
    assert "ErrorEnvelope" in schema["components"]["schemas"]


def test_lifespan_checks_migrations_before_seeding(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    monkeypatch.setattr(api_module, "check_database_migrations", lambda: events.append("check"))
    monkeypatch.setattr(api_module, "seed_on_startup", lambda: events.append("seed"))

    with TestClient(create_app()) as client:
        assert client.get(f"{API_PREFIX}/health").status_code == 200

    assert events == ["check", "seed"]


def test_current_database_migration_head_matches_alembic_code(
    db_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_module, "engine", db_engine)
    api_module.check_database_migrations()


def test_migration_head_mismatch_blocks_startup(db_engine: Engine) -> None:
    with db_engine.connect() as connection, pytest.raises(RuntimeError, match="do not match code"):
        verify_migration_heads(connection, {"wrong-revision"})
